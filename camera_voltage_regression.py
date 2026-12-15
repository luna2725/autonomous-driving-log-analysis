"""Offline regression example for a one-byte diagnostic voltage signal.

Install: python -m pip install scikit-learn
Demo: python camera_voltage_regression.py demo --model voltage_model.example.json
Train: python camera_voltage_regression.py train trace.trc --config signal.local.json --model voltage_model.local.json
Predict: python camera_voltage_regression.py predict 32 --model voltage_model.example.json

The configuration identifies the response CAN ID, two-byte diagnostic DID,
and scale. Example (synthetic): {"response_id":"123", "did":"AB CD", "scale":0.1}
Only standard-addressed ISO-TP single-frame responses in PCAN text traces are
supported. Labels come from the configured scale, not independent measurements.
"""

import argparse
import json
import math
import re
from pathlib import Path

from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

LINE = re.compile(r'^\s*(\d+)\)\s+([\d.]+)\s+(\d+)\s+(Rx|Tx)\s+([0-9A-Fa-f]+)\s+\S+\s+(\d+)\s+((?:[0-9A-Fa-f]{2}\s*)+)$')


def read_config(path):
    config = json.loads(Path(path).read_text(encoding='utf-8'))
    response_id = int(config['response_id'], 16)
    did = bytes.fromhex(config['did'])
    scale = float(config['scale'])
    if len(did) != 2 or not 0 <= response_id <= 0x1FFFFFFF or not math.isfinite(scale) or scale <= 0:
        raise ValueError('응답 ID, 2바이트 DID, 양수 배율을 확인하세요.')
    return response_id, did, scale


def read_signal(path, response_id, did):
    rows = []
    with Path(path).open(encoding='ascii', errors='replace') as trace:
        for line in trace:
            match = LINE.match(line.strip())
            if not match or int(match[5], 16) != response_id:
                continue
            data = bytes.fromhex(match[7])
            if len(data) != int(match[6]) or len(data) < 5:
                continue
            if data[0] == 0x04 and data[1] == 0x62 and data[2:4] == did:
                rows.append((float(match[2]), data[4]))
    return sorted(rows, key=lambda row: row[0])


def train(rows, scale, model_path, source):
    if len(rows) < 8:
        raise ValueError('단일 바이트 응답이 8개 이상 필요합니다.')
    split = int(len(rows) * 0.75)
    train_rows, test_rows = rows[:split], rows[split:]
    if len({v for _, v in train_rows}) < 2:
        raise ValueError('학습 구간에 서로 다른 바이트 값이 필요합니다.')
    model = LinearRegression().fit([[v] for _, v in train_rows],
                                   [v * scale for _, v in train_rows])
    mae = mean_absolute_error([v * scale for _, v in test_rows],
                              model.predict([[v] for _, v in test_rows]))
    saved = {'model': 'linear_regression', 'coefficient': float(model.coef_[0]),
             'intercept': float(model.intercept_), 'train_count': len(train_rows),
             'test_count': len(test_rows), 'test_mae_vs_scaled_byte': float(mae),
             'label_source': source}
    Path(model_path).write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(saved, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    demo = commands.add_parser('demo')
    demo.add_argument('--model', required=True)
    training = commands.add_parser('train')
    training.add_argument('trace')
    training.add_argument('--config', required=True)
    training.add_argument('--model', required=True)
    prediction = commands.add_parser('predict')
    prediction.add_argument('raw_hex')
    prediction.add_argument('--model', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'demo':
            train(list(enumerate([40, 50, 60, 50] * 5)), 0.1, args.model, 'synthetic byte × 0.1')
        elif args.command == 'train':
            response_id, did, scale = read_config(args.config)
            train(read_signal(args.trace, response_id, did), scale, args.model, 'configured byte × scale')
        else:
            raw = int(args.raw_hex, 16)
            if not 0 <= raw <= 255:
                raise ValueError('16진수 한 바이트를 입력하세요.')
            model = json.loads(Path(args.model).read_text(encoding='utf-8'))
            if model.get('model') != 'linear_regression':
                raise ValueError('선형회귀 모델 파일이 아닙니다.')
            print(f"전압 예측값 {model['coefficient'] * raw + model['intercept']:.2f} V")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'입력 오류 {error}\n')


if __name__ == '__main__':
    main()

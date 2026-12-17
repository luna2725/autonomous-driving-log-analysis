"""Offline regression example for a one-byte diagnostic voltage signal.

Install: python -m pip install scikit-learn
Demo: python camera_voltage_regression.py demo --model voltage_model.example.json
Train: python camera_voltage_regression.py train trace.trc --config signal.local.json --model voltage_model.local.json
Predict: python camera_voltage_regression.py predict 32 --model voltage_model.example.json
Predict file: python camera_voltage_regression.py predict-file values.txt --model voltage_model.example.json
Predict frame: python camera_voltage_regression.py predict-frame 04 62 AB CD 8D AA AA AA --model voltage_model.example.json
Predict frames: python camera_voltage_regression.py predict-frame frames.txt --model voltage_model.example.json

The configuration identifies the response CAN ID, two-byte diagnostic DID,
and scale. Example (synthetic): {"response_id":"123", "did":"AB CD", "scale":0.1}
Only standard-addressed ISO-TP single-frame responses in PCAN text traces are
supported. Labels come from the configured scale, not independent measurements.
"""

# 입력 명령과 옵션(demo/train/predict)을 처리하는 표준 라이브러리입니다.
import argparse
# JSON 설정을 읽고 학습된 회귀식의 계수·절편 등을 JSON에 저장합니다.
import json
# 배율이 유한한 실수인지 검사하는 데 사용합니다.
import math
# 정규표현식으로 PCAN 텍스트 로그 한 줄의 구성 요소를 분리합니다.
import re
# 로그·설정·모델 파일의 읽기와 저장을 처리합니다.
from pathlib import Path

# 선형회귀는 연속적인 수치 y를 입력 x의 선형식 y = ax + b로 추정합니다.
from sklearn.linear_model import LinearRegression
# MAE(평균 절대 오차)는 정답과 예측값 차이의 절댓값 평균입니다.
# 전압을 평가할 경우 단위는 V입니다.
from sklearn.metrics import mean_absolute_error

# TRC 형식의 한 줄을 인식할 정규표현식입니다.
# 그룹 1=메시지 번호, 2=시간(ms), 3=버스, 4=Rx/Tx 방향, 5=CAN ID,
# 그룹 6=데이터 길이, 7=16진수 데이터 문자열입니다.
# 표준 주소 방식의 예시 형식에 맞추며 다른 형식의 로그는 별도 파서가 필요합니다.
LINE = re.compile(r'^\s*(\d+)\)\s+([\d.]+)\s+(\d+)\s+(Rx|Tx)\s+([0-9A-Fa-f]+)\s+\S+\s+(\d+)\s+((?:[0-9A-Fa-f]{2}\s*)+)$')


# 실제 신호의 식별자와 배율은 공개 코드에 직접 넣지 않고 설정 파일에서 읽습니다.
def read_config(path):
    # JSON 파일 내용을 문자열로 읽어 딕셔너리로 변환합니다.
    config = json.loads(Path(path).read_text(encoding='utf-8'))
    # 응답 CAN ID를 16진수 문자열에서 정수로 바꿉니다.
    response_id = int(config['response_id'], 16)
    # DID(Data Identifier)는 진단 항목을 구분하는 식별자입니다.
    # bytes.fromhex()로 공백 포함 16진수 문자열을 실제 바이트열로 변환합니다.
    did = bytes.fromhex(config['did'])
    # 검산식의 배율입니다. 예를 들어 10으로 나누는 규칙은 scale=0.1입니다.
    scale = float(config['scale'])
    # DID 2바이트, CAN ID 허용 범위, 유한한 양수 배율 조건을 검사합니다.
    if len(did) != 2 or not 0 <= response_id <= 0x1FFFFFFF or not math.isfinite(scale) or scale <= 0:
        raise ValueError('응답 ID, 2바이트 DID, 양수 배율을 확인하세요.')
    return response_id, did, scale


# PCAN 로그에서 설정한 진단 항목의 단일 바이트 값을 추출하는 함수입니다.
def read_signal(path, response_id, did):
    # (시간, 원시 바이트 값) 튜플을 모읍니다.
    rows = []
    # 로그 헤더에 다른 문자 인코딩이 있어도 ASCII 프레임 부분을 읽을 수 있게 합니다.
    with Path(path).open(encoding='ascii', errors='replace') as trace:
        # 로그를 한 줄씩 읽으므로 파일 전체를 한꺼번에 메모리에 올리지 않습니다.
        for line in trace:
            # 정규표현식으로 프레임 형식인지 확인합니다. 주석 헤더는 제외됩니다.
            match = LINE.match(line.strip())
            # 형식이 다르거나 목표 응답 CAN ID가 아니면 다음 줄로 이동합니다.
            if not match or int(match[5], 16) != response_id:
                continue
            # 16진수 문자열을 바이트열로 바꾸면 data[i]는 0~255 정수입니다.
            data = bytes.fromhex(match[7])
            # 기록된 길이와 실제 바이트 수가 일치하는지, 읽을 위치가 존재하는지 검사합니다.
            if len(data) != int(match[6]) or len(data) < 5:
                continue
            # 가상 공개 예시: 04 62 AB CD 32 AA AA AA.
            # data[0] = 04: ISO-TP 단일 프레임의 유효 페이로드 길이(4바이트).
            # data[1] = 62: 진단 서비스 22의 긍정 응답 코드.
            # data[2:4] = 두 바이트 DID. CAN ID와 DID가 모두 맞아야 대상 응답입니다.
            # data[4] = 실제 신호 바이트. 그 뒤의 패딩은 학습 입력에서 제외합니다.
            # 다중 프레임(SN으로 구분되는 연속 응답) 재조립은 구현하지 않았습니다.
            if data[0] == 0x04 and data[1] == 0x62 and data[2:4] == did:
                # 시간과 해당 데이터 바이트만 학습에 사용할 관측값으로 저장합니다.
                rows.append((float(match[2]), data[4]))
    # 시간 기준으로 정렬해 이후 시간순 학습·평가 분리에 사용합니다.
    return sorted(rows, key=lambda row: row[0])


# 추출한 관측값과 검산식으로 선형회귀 모델을 학습하는 함수입니다.
def train(rows, scale, model_path, source):
    # 예제 코드의 최소 관측 개수 조건입니다. 충분한 실제 데이터라는 보장은 아닙니다.
    if len(rows) < 8:
        raise ValueError('단일 바이트 응답이 8개 이상 필요합니다.')
    # 앞쪽 75%는 학습, 뒤쪽 25%는 평가에 사용합니다.
    # 같은 수집 기록 안에서의 시간순 분리이며 독립 주행 세션 검증은 아닙니다.
    split = int(len(rows) * 0.75)
    # 리스트 슬라이싱으로 학습 구간과 평가 구간을 분리합니다.
    train_rows, test_rows = rows[:split], rows[split:]
    # 집합으로 서로 다른 x의 개수를 셉니다. 값이 하나뿐이면 기울기를 의미 있게 추정하기 어렵습니다.
    if len({v for _, v in train_rows}) < 2:
        raise ValueError('학습 구간에 서로 다른 바이트 값이 필요합니다.')
    # X는 바이트 정수 값입니다. sklearn 입력 형식에 맞춰 [[x1], [x2], ...]로 구성합니다.
    # y는 검산식 x × scale로 만든 정답입니다. 예: 140 × 0.1 = 14.0V.
    # _는 튜플의 시간 값을 사용하지 않는다는 뜻입니다.
    # fit()은 최소제곱법으로 기울기 a와 절편 b를 학습합니다.
    # 정답이 이미 검산식으로 생성되므로 이 예제는 해당 식을 재현하는 학습입니다.
    model = LinearRegression().fit([[v] for _, v in train_rows],
                                   [v * scale for _, v in train_rows])
    # 학습에 사용하지 않은 뒤쪽 데이터에 predict()를 적용합니다.
    # 평가 정답 역시 같은 검산식으로 생성합니다. MAE가 0에 가까워도 독립 측정 정확도를 의미하지 않습니다.
    mae = mean_absolute_error([v * scale for _, v in test_rows],
                              model.predict([[v] for _, v in test_rows]))
    # 학습한 기울기(coef_)와 절편(intercept_), 데이터 개수, 평가 오차, 정답 출처를 기록합니다.
    # 모델 전체를 직렬화하는 대신 단순 회귀식에 필요한 숫자만 저장합니다.
    saved = {'model': 'linear_regression', 'coefficient': float(model.coef_[0]),
             'intercept': float(model.intercept_), 'train_count': len(train_rows),
             'test_count': len(test_rows), 'test_mae_vs_scaled_byte': float(mae),
             'label_source': source}
    # ensure_ascii=False는 한글 등 비ASCII 문자를 그대로 유지하며 indent=2는 들여쓰기입니다.
    Path(model_path).write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding='utf-8')
    # 저장된 결과와 동일한 내용을 화면에 출력합니다.
    print(json.dumps(saved, ensure_ascii=False, indent=2))


# 저장된 선형회귀 모델 파일(JSON)을 읽고 형식을 확인합니다.
def load_model(path):
    model = json.loads(Path(path).read_text(encoding='utf-8'))
    # 다른 종류의 모델 파일이 잘못 입력된 경우를 확인합니다.
    if model.get('model') != 'linear_regression':
        raise ValueError('선형회귀 모델 파일이 아닙니다.')
    return model


# 16진수 한 바이트 문자열을 0~255 정수로 바꿉니다. 범위를 벗어나면 거부합니다.
def parse_hex_byte(text):
    try:
        raw = int(text.upper().removesuffix('H'), 16)
    except ValueError:
        raise ValueError(f'16진수 바이트를 입력하세요 (예: 09, 9h, 8C): {text}') from None
    if not 0 <= raw <= 255:
        raise ValueError('16진수 한 바이트(00~FF)를 입력하세요: ' + text)
    return raw


# 학습한 y = ax + b 식에 x를 대입해 전압을 계산합니다.
def to_voltage(model, raw):
    return model['coefficient'] * raw + model['intercept']


# 명령줄 또는 텍스트 파일에서 16진수 바이트 여러 개를 읽습니다.
# 공백, 쉼표, 줄바꿈으로 구분하고, # 로 시작하는 줄은 설명(주석)으로 건너뜁니다.
def parse_values(lines):
    values = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        values.extend(parse_hex_byte(token) for token in re.split(r'[\s,]+', line) if token)
    if not values:
        raise ValueError('값이 하나도 없습니다.')
    return values


# 8바이트 진단 응답 한 줄(예: 04 62 AB CD 8D AA AA AA)에서 신호 바이트를 꺼냅니다.
# 학습 때 읽는 형식과 같습니다. data[0]=04(길이), data[1]=62(긍정 응답), data[2:4]=DID, data[4]=신호 바이트.
def parse_frame(text, did=None):
    data = [parse_hex_byte(token) for token in re.split(r'[\s,]+', text.strip()) if token]
    if not 5 <= len(data) <= 8:
        raise ValueError('프레임은 5~8바이트여야 합니다.')
    if data[0] != 0x04 or data[1] != 0x62:
        raise ValueError('04 62 로 시작하는 진단 응답 형식이 아닙니다.')
    if did is not None and bytes(data[2:4]) != did:
        raise ValueError('DID가 설정한 값과 다릅니다.')
    return data, data[4]


# 사용자가 선택한 명령에 따라 학습 또는 예측을 실행합니다.
def main():
    # 설명 문서와 함께 명령줄 인자 파서를 만듭니다.
    parser = argparse.ArgumentParser(description=__doc__)
    # demo, train, predict, predict-file 중 하나의 하위 명령이 반드시 필요합니다.
    commands = parser.add_subparsers(dest='command', required=True)
    # demo: 외부 로그 없이 가상 데이터로 모델을 학습합니다.
    demo = commands.add_parser('demo')
    demo.add_argument('--model', required=True)
    # train: 사용자가 로컬에 보관한 실제 로그와 설정 파일로 학습합니다.
    training = commands.add_parser('train')
    training.add_argument('trace')
    training.add_argument('--config', required=True)
    training.add_argument('--model', required=True)
    # predict: 학습된 계수와 절편을 읽고 새 16진수 바이트의 전압을 계산합니다.
    prediction = commands.add_parser('predict')
    prediction.add_argument('raw_hex', nargs='+')
    prediction.add_argument('--model', required=True)
    # predict-file: 텍스트 파일에 적은 16진수 바이트 여러 개를 한 번에 전압으로 계산합니다.
    batch = commands.add_parser('predict-file')
    batch.add_argument('values_file')
    batch.add_argument('--model', required=True)
    # predict-frame: 프레임 전체(예: 04 62 AB CD 8D AA AA AA)를 넣으면 신호 바이트를 찾아 전압을 계산합니다.
    frame = commands.add_parser('predict-frame')
    frame.add_argument('frame_input', nargs='+')
    frame.add_argument('--did')
    frame.add_argument('--model', required=True)
    # 명령줄에 입력된 옵션을 args 객체로 변환합니다.
    args = parser.parse_args()
    try:
        # 가상 데이터는 4개의 원시값을 5번 반복한 20개 관측입니다.
        # enumerate는 각 값에 순번을 붙여 (순번, 값) 형태를 만듭니다.
        if args.command == 'demo':
            train(list(enumerate([40, 50, 60, 50] * 5)), 0.1, args.model, 'synthetic byte × 0.1')
        # 실제 로그 모드: 설정 -> 대상 신호 추출 -> 모델 학습 순서로 진행합니다.
        elif args.command == 'train':
            response_id, did, scale = read_config(args.config)
            train(read_signal(args.trace, response_id, did), scale, args.model, 'configured byte × scale')
        elif args.command == 'predict-frame':
            model = load_model(args.model)
            did = bytes.fromhex(args.did) if args.did is not None else None
            if did is not None and len(did) != 2:
                raise ValueError('DID는 2바이트여야 합니다.')
            source = ' '.join(args.frame_input)
            if len(args.frame_input) == 1 and '\n' not in source and Path(source).is_file():
                source = Path(source).read_text(encoding='utf-8-sig')
            done = 0
            for number, text in enumerate(source.splitlines(), 1):
                text = text.strip()
                if not text or text.startswith('#'):
                    continue
                try:
                    data, raw = parse_frame(text, did)
                except ValueError as problem:
                    print(f'{number}번째 입력을 건너뜁니다: {problem}')
                    continue
                shown = ' '.join(f'{b:02X}' for b in data)
                print(f'{shown} -> 신호 바이트 {raw:02X}({raw}) -> 전압 {to_voltage(model, raw):.2f} V')
                done += 1
            if done == 0:
                raise ValueError('계산할 수 있는 프레임이 없습니다.')
        else:
            model = load_model(args.model)
            if args.command == 'predict-file':
                with Path(args.values_file).open(encoding='utf-8-sig') as file:
                    values = parse_values(file)
            else:
                values = parse_values(args.raw_hex)
                if len(values) == 1:
                    print(f'전압 예측값 {to_voltage(model, values[0]):.2f} V')
                    return
            print('값(16진) 값(10진)  전압(V)')
            for raw in values:
                print(f'       {raw:02X} {raw:>9d} {to_voltage(model, raw):>9.2f}')
            print(f'총 {len(values)}개 계산했습니다.')
    # 잘못된 파일 경로, 입력 형식, 필수 설정 누락 등을 안내하고 종료합니다.
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'입력 오류 {error}\n')


# 이 파일을 직접 실행했을 때에만 명령줄 프로그램을 시작합니다.
if __name__ == '__main__':
    main()

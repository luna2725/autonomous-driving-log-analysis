# 자율주행 차량 로그 분석

2024년 7~8월 인턴에서 팀으로 차량 진단 로그를 수작업으로 해석한 경험과, 그 비효율을 줄이기 위해 구상해 교내 아이디어 대회(2024년, 장려상)에 제안한 자동화 아이디어를 정리한 저장소입니다. 이 저장소의 코드는 2026년 12월에 핵심 구조만 간단히 구현한 예시이며, 인턴 당시 사용한 도구가 아닙니다.

## 진행 과정

- 차량 매뉴얼을 참고해 기능별 작동 조건을 정리했습니다.
- 차량 OBD-II 단자에 CAN 인터페이스를 연결하고 기능을 조건별로 작동시키며 진단기 값과 PCAN-Explorer의 CAN 로그를 기록했습니다.
- 같은 기능의 조건별 로그를 비교해 달라지는 바이트 위치를 찾았습니다.
- 달라지는 바이트 위치가 그 기능에 대응하는 위치라고 가설을 세우고 검증했습니다.
- 바이트 값을 변환해 진단기 값과 대조하고 확인한 내용과 추정한 내용을 구분해 정리했습니다.

## 확인한 점

기능 상태에 따라 달라지는 응답 데이터를 비교하고 진단기 값과 대조해 해석을 확인했습니다. 원본 로그와 상세 신호 정의는 이 저장소에 싣지 않았습니다.

## 코드

이 저장소의 코드는 미리 정한 매핑을 이용하는 간단한 규칙 기반 예시입니다. 로그를 입력하면 등록된 CAN ID와 바이트 위치를 찾아 상태를 출력합니다. 실제 차량에 적용하려면 실험으로 확인한 매핑을 정리해야 합니다.

현재 코드는 단일 프레임의 고정 위치만 조회하며, 여러 프레임 재조립과 배율 변환(곱셈·나눗셈)은 구현하지 않았습니다.

실제 매핑은 로컬의 `function_mapping.local.json`에 저장하면 코드가 이를 우선 사용합니다. 이 파일은 Git에서 제외됩니다. 공개된 `function_mapping.json`은 실행 방법을 보여주기 위한 가상 예시입니다.

## 실행 방법

`python can_log_decoder.py`를 실행한 뒤 기능 이름과 CAN 로그 배열을 입력합니다. 로컬 매핑 파일이 없으면 공개 예시 매핑을 사용합니다.

원본 PCAN 로그와 실제 매핑은 공개하지 않았습니다. 로그 파일과 차량 데이터 엑셀도 실수로 추가되지 않도록 Git에서 제외했습니다.

## 전방카메라 전압 회귀 예시

`camera_voltage_regression.py`는 PCAN 텍스트 로그의 단일 프레임 진단 응답에서 한 바이트를 추출하고, 설정한 배율로 만든 값에 선형회귀를 학습하는 예시입니다. CAN ID와 진단 식별자는 로컬 설정으로 관리합니다. 다중 프레임 재조립은 지원하지 않습니다.

### 가상 데이터로 실행

```bash
python -m pip install scikit-learn
python camera_voltage_regression.py demo --model voltage_model.example.json
python camera_voltage_regression.py predict 32 --model voltage_model.example.json
```

저장된 예시 모델은 가상 데이터로 학습했습니다.

### 여러 값의 전압 예측

16진수 바이트(00~FF)를 공백으로 구분해 입력하거나 `values.txt`에 저장해 계산합니다. 파일에서는 쉼표와 줄바꿈도 사용할 수 있고, 빈 줄과 `#`으로 시작하는 줄은 건너뜁니다.

```bash
python camera_voltage_regression.py predict 28 32 3C --model voltage_model.example.json
python camera_voltage_regression.py predict-file values.txt --model voltage_model.example.json
```

예시 모델에서 `28 32 3C`는 입력 순서대로 4.00 V, 5.00 V, 6.00 V입니다.

### 진단 응답 프레임으로 전압 예측

`04 62`로 시작하는 5~8바이트 응답에서 다섯 번째 바이트를 읽습니다. 파일에는 한 줄에 한 프레임씩 적습니다. `--did "AB CD"`를 지정하면 식별자가 다른 줄은 건너뜁니다.

```bash
python camera_voltage_regression.py predict-frame examples/frames.txt --did "AB CD" --model voltage_model.example.json
python camera_voltage_regression.py predict-frame 04 62 AB CD 8D AA AA AA --model voltage_model.example.json
```

### 로컬 로그로 학습

`signal.local.json`에 실제로 확인한 응답 ID, 2바이트 식별자, 배율을 입력합니다. 아래 값은 형식 설명용 가상 값입니다.

```json
{"response_id": "123", "did": "AB CD", "scale": 0.1}
```

```bash
python camera_voltage_regression.py train trace.trc --config signal.local.json --model voltage_model.local.json
python camera_voltage_regression.py predict 32 --model voltage_model.local.json
```

시간순 앞 75%를 학습하고 뒤 25%를 평가합니다. 정답은 설정한 바이트와 배율로 계산하므로 평가 오차는 해당 계산을 재현하는 정도를 보여줍니다. 독립적인 전압 측정값을 이용한 정확도 검증은 별도로 필요합니다. 실제 로그, 신호 설정, 학습 모델은 공개하지 않습니다.

### 약 4초 분량의 실제 로그 발췌

`examples/camera_voltage_excerpt.txt`에는 한 구간에서 기록한 전압 응답 3개만 남겼습니다. 원래 데이터 바이트와 응답 간 시간 간격을 유지하고 CAN ID와 진단 식별자를 예시 값으로 바꿨습니다. 시간은 첫 응답을 0ms로 맞췄으며 다른 항목과 원본 헤더는 제외했습니다.

공개 코드로 읽기

```bash
python -c "from camera_voltage_regression import read_signal; print(read_signal('examples/camera_voltage_excerpt.txt', 0x123, bytes.fromhex('AB CD')))"
```

이 발췌본은 형식과 추출 결과 확인용입니다. 학습에는 최소 8개 응답과 서로 다른 학습 값이 필요하므로 발췌본만으로는 학습할 수 없습니다.

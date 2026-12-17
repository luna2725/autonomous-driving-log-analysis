# 차량 CAN 로그의 기능 상태를 해석하는 규칙 기반 프로그램입니다.
# 학습 없이, 미리 확인한 바이트 위치와 값-상태 대응표를 이용합니다.
# JSON(키와 값으로 이루어진 데이터 형식)으로 로그와 대응표를 읽습니다.
import json
# Path를 사용하면 실행 위치와 관계없이 코드 파일 기준으로 경로를 다룰 수 있습니다.
from pathlib import Path


# 현재 파이썬 파일의 절대 경로에서 부모 폴더를 구합니다.
BASE_DIR = Path(__file__).resolve().parent
# 실제 차량에서 확인한 신호 정의를 저장하는 비공개 설정 파일입니다.
LOCAL_MAPPING_FILE = BASE_DIR / "function_mapping.local.json"
# 로컬 설정이 없을 때는 GitHub에 공개된 가상 예시 대응표를 사용합니다.
MAPPING_FILE = BASE_DIR / "function_mapping.json"


def normalize_can_id(value):
    """CAN ID 표기에서 0x와 h를 제거하고 대문자로 통일합니다."""
    # 예를 들어 '0x123', '123h'를 모두 '123'으로 바꿔 문자열 비교를 쉽게 합니다.
    # strip은 앞뒤 공백을 없애고 upper는 영문자를 대문자로 바꿉니다.
    return str(value).strip().upper().replace("0X", "").removesuffix("H")


def to_byte(value):
    """정수 또는 '0x01'/'01' 형식의 16진수 바이트를 정수로 바꿉니다."""
    # 이미 정수로 입력된 바이트는 다시 16진수로 변환하지 않습니다.
    if isinstance(value, int):
        # 1바이트는 8비트이므로 표현 가능한 범위는 0~255입니다.
        if not 0 <= value <= 255:
            raise ValueError(f"바이트 범위를 벗어난 값입니다: {value}")
        return value

    # '0x8C'처럼 접두사가 있는 문자열도 처리할 수 있게 정리합니다.
    text = str(value).strip().upper().replace("0X", "")
    # int(문자열, 16)은 16진수 문자열을 정수로 바꿉니다. 예: '8C' -> 140.
    number = int(text, 16)
    if not 0 <= number <= 255:
        raise ValueError(f"바이트 범위를 벗어난 값입니다: {value}")
    return number


def load_mappings():
    # 실제 매핑은 로컬 파일이 있으면 이를 우선 사용합니다.
    # 로컬 매핑 파일은 저장소에 올리지 않고, 없으면 공개 예시를 사용합니다.
    # 조건 표현식: 로컬 파일이 존재하면 그것을 선택하고, 아니면 예시 파일을 선택합니다.
    mapping_file = LOCAL_MAPPING_FILE if LOCAL_MAPPING_FILE.exists() else MAPPING_FILE
    # 두 파일이 모두 없다면 빈 딕셔너리를 반환해 실행을 중단할 수 있게 합니다.
    if not mapping_file.exists():
        return {}

    # with 블록을 사용하면 파일을 읽은 뒤 자동으로 닫습니다.
    # json.load()는 JSON 파일을 파이썬 딕셔너리 등으로 변환합니다.
    with mapping_file.open("r", encoding="utf-8") as file:
        return json.load(file)


def decode_function(function_name, frames, mappings):
    """미리 등록한 CAN 신호 매핑으로 기능 상태를 해석합니다."""
    # 입력한 기능 이름을 키로 사용해 해당 기능의 해석 규칙을 가져옵니다.
    config = mappings.get(function_name)
    if config is None:
        return f"{function_name} 기능의 매핑이 등록되어 있지 않습니다."

    # CAN ID는 메시지를 식별하는 번호입니다. 동일한 표기로 정리해 비교합니다.
    expected_id = normalize_can_id(config["can_id"])
    # byte_index는 읽을 바이트의 위치입니다. 파이썬은 0부터 세므로 0은 첫 바이트입니다.
    data_index = int(config["byte_index"])
    # 하나의 바이트에 여러 상태 비트가 있을 수 있으므로 필요한 비트만 선택합니다.
    # 기본 마스크 0xFF(11111111)는 모든 비트를 유지합니다.
    # int(문자열, 0)은 0x 접두사 등 진법 표시를 해석합니다.
    mask = int(config.get("mask", "0xFF"), 0)
    # 비트 선택 후 오른쪽으로 이동할 칸 수입니다. 기본값 0은 이동하지 않습니다.
    shift = int(config.get("shift", 0))
    # 동일한 CAN ID로 여러 진단 응답이 올 수 있으므로 데이터 앞부분도 조건으로 지정할 수 있습니다.
    # 예: 서비스 코드와 진단 식별자를 접두사로 지정합니다. 생략하면 빈 목록입니다.
    expected_prefix = [
        to_byte(value) for value in config.get("data_prefix", [])
    ]

    # 설정 조건을 만족하는 프레임의 데이터만 이 리스트에 모읍니다.
    matched = []
    # 입력한 로그 배열을 처음부터 끝까지 한 프레임씩 탐색합니다.
    for frame in frames:
        # 찾으려는 CAN ID와 다르면 continue로 다음 프레임으로 넘어갑니다.
        if normalize_can_id(frame.get("can_id", "")) != expected_id:
            continue

        # 리스트 컴프리헨션으로 각 16진수 바이트를 정수로 변환합니다.
        data = [to_byte(value) for value in frame.get("data", [])]
        # 데이터가 지정 위치보다 짧다면 해당 프레임을 건너뜁니다.
        if data_index >= len(data):
            continue
        # 접두사가 지정된 경우, 실제 데이터의 시작 부분과 일치하는지 비교합니다.
        if expected_prefix and data[:len(expected_prefix)] != expected_prefix:
            continue

        # ID, 길이, 접두사 조건을 모두 통과한 데이터입니다.
        matched.append(data)

    # 일치한 프레임이 없으면 추측해서 상태를 출력하지 않고 안내합니다.
    if not matched:
        return f"{function_name}에 해당하는 CAN 로그를 찾지 못했습니다."

    # 로그 배열의 마지막 일치 프레임을 현재 상태로 해석합니다.
    # -1은 목록의 마지막 원소입니다. 입력 배열이 시간순이라는 전제입니다.
    data = matched[-1]
    # &는 비트 AND 연산, >>는 오른쪽 비트 이동 연산입니다.
    # 예: 04(00000100) & 04 = 04, 이를 2비트 이동하면 1이 됩니다.
    # 마스크와 이동을 생략하면 지정한 바이트 전체를 해석합니다.
    raw_value = (data[data_index] & mask) >> shift
    # JSON의 객체 키는 문자열이므로 정수 raw_value를 str()로 변환해 상태표에서 조회합니다.
    # 예: 가상 대응표에서 '0'은 꺼짐, '1'은 켜짐으로 정할 수 있습니다.
    state = config.get("states", {}).get(str(raw_value))

    # 추출된 값에 해당하는 상태 이름이 없으면 원시값을 16진수로 보여줍니다.
    if state is None:
        return (
            f"{function_name} 기능의 값은 확인했지만 상태 매핑이 없습니다 "
            f"(원시값: 0x{raw_value:X})."
        )

    # 대응 규칙에서 찾은 상태를 사람이 이해할 수 있는 문장으로 반환합니다.
    return f"{function_name} 기능은 {state} 상태입니다."


# 명령줄에서 프로그램을 실행할 때 호출하는 함수입니다.
def main():
    # 사용자 입력을 받기 전에 기능별 매핑을 먼저 불러옵니다.
    mappings = load_mappings()
    if not mappings:
        print("function_mapping.json에 기능별 매핑을 먼저 등록하세요.")
        return

    # 기능 이름을 입력받은 뒤 앞뒤 공백을 제거합니다.
    function_name = input("기능 이름은 무엇인가요? ").strip()
    # 로그는 한 줄짜리 JSON 배열로 받습니다. 예: [{"can_id":"123","data":["01"]}].
    log_text = input("CAN 로그 배열(JSON)을 입력하세요: ").strip()

    try:
        # JSON 문자열을 파이썬 객체로 변환합니다. 배열은 list가 됩니다.
        frames = json.loads(log_text)
        # 여러 프레임을 순서대로 처리하므로 최상위 입력이 배열인지 확인합니다.
        if not isinstance(frames, list):
            raise ValueError("로그 입력은 배열이어야 합니다.")
        # 상태 해석 함수의 반환 문자열을 화면에 출력합니다.
        print(decode_function(function_name, frames, mappings))
    # JSON 형식, 필수 키, 변환값 관련 오류를 사용자에게 알립니다.
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print(f"입력 형식을 확인해 주세요: {error}")


# 직접 실행할 때만 main()을 호출합니다. 다른 코드에서 import할 때는 실행하지 않습니다.
if __name__ == "__main__":
    main()

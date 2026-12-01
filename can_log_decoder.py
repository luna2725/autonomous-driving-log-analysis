import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
LOCAL_MAPPING_FILE = BASE_DIR / "function_mapping.local.json"
MAPPING_FILE = BASE_DIR / "function_mapping.json"


def normalize_can_id(value):
    """CAN ID 표기에서 0x와 h를 제거하고 대문자로 통일합니다."""
    return str(value).strip().upper().replace("0X", "").removesuffix("H")


def to_byte(value):
    """정수 또는 '0x01'/'01' 형식의 16진수 바이트를 정수로 바꿉니다."""
    if isinstance(value, int):
        if not 0 <= value <= 255:
            raise ValueError(f"바이트 범위를 벗어난 값입니다: {value}")
        return value

    text = str(value).strip().upper().replace("0X", "")
    number = int(text, 16)
    if not 0 <= number <= 255:
        raise ValueError(f"바이트 범위를 벗어난 값입니다: {value}")
    return number


def load_mappings():
    # 실제 매핑은 로컬 파일이 있으면 이를 우선 사용합니다.
    # 로컬 매핑 파일은 저장소에 올리지 않고, 없으면 공개 예시를 사용합니다.
    mapping_file = LOCAL_MAPPING_FILE if LOCAL_MAPPING_FILE.exists() else MAPPING_FILE
    if not mapping_file.exists():
        return {}

    with mapping_file.open("r", encoding="utf-8") as file:
        return json.load(file)


def decode_function(function_name, frames, mappings):
    """미리 등록한 CAN 신호 매핑으로 기능 상태를 해석합니다."""
    config = mappings.get(function_name)
    if config is None:
        return f"{function_name} 기능의 매핑이 등록되어 있지 않습니다."

    expected_id = normalize_can_id(config["can_id"])
    data_index = int(config["byte_index"])
    mask = int(config.get("mask", "0xFF"), 0)
    shift = int(config.get("shift", 0))
    expected_prefix = [
        to_byte(value) for value in config.get("data_prefix", [])
    ]

    matched = []
    for frame in frames:
        if normalize_can_id(frame.get("can_id", "")) != expected_id:
            continue

        data = [to_byte(value) for value in frame.get("data", [])]
        if data_index >= len(data):
            continue
        if expected_prefix and data[:len(expected_prefix)] != expected_prefix:
            continue

        matched.append(data)

    if not matched:
        return f"{function_name}에 해당하는 CAN 로그를 찾지 못했습니다."

    # 로그 배열의 마지막 일치 프레임을 현재 상태로 해석합니다.
    data = matched[-1]
    raw_value = (data[data_index] & mask) >> shift
    state = config.get("states", {}).get(str(raw_value))

    if state is None:
        return (
            f"{function_name} 기능의 값은 확인했지만 상태 매핑이 없습니다 "
            f"(원시값: 0x{raw_value:X})."
        )

    return f"{function_name} 기능은 {state} 상태입니다."


def main():
    mappings = load_mappings()
    if not mappings:
        print("function_mapping.json에 기능별 매핑을 먼저 등록하세요.")
        return

    function_name = input("기능 이름은 무엇인가요? ").strip()
    log_text = input("CAN 로그 배열(JSON)을 입력하세요: ").strip()

    try:
        frames = json.loads(log_text)
        if not isinstance(frames, list):
            raise ValueError("로그 입력은 배열이어야 합니다.")
        print(decode_function(function_name, frames, mappings))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print(f"입력 형식을 확인해 주세요: {error}")


if __name__ == "__main__":
    main()

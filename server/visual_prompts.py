"""Shared text-only preferences for local camera inference."""
DEFAULTS = {
    'Qwen': '用一句简短的中文描述你看到的画面，优先描述最显眼的物体、人物及其动作。',
    'Apple': 'Briefly describe what you see in this image, focusing on the most prominent objects, people and actions.',
}


def checked(value):
    if not isinstance(value, str):
        raise ValueError('Expected text')
    value = value.strip()
    if (not value or len(value) > 400 or '<|' in value or '<image>' in value
            or any(ord(ch) < 32 and ch not in '\r\n\t' for ch in value)):
        raise ValueError('Invalid prompt')
    value.encode('utf-8')
    return value


def updated(current, change):
    if not isinstance(change, dict) or not change or not change.keys() <= DEFAULTS.keys():
        raise ValueError('Unknown model')
    return {**current, **{k: DEFAULTS[k] if v is None else checked(v) for k,v in change.items()}}

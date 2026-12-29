"""軍師の差し替え口。

軍師とは decide(view) を持つもの。view はJSONにできる辞書、返すのも次の形の辞書。
    {"plan": "全軍の狙い", "memo": "次ターンの自分への覚え書き", "orders": [
        {"unit": "fukami", "action": "attack", "target": "sakomizu", "aim": "この命令の狙い"}, …]}
新しい軍師（将来のAI軍師など）は REGISTRY に名前を足すだけで使える。
"""
from .campaign import CampaignStrategist
from .grand import GrandStrategist
from .rule import RuleStrategist
from .scheme import SchemeStrategist

REGISTRY = {"rule": RuleStrategist, "scheme": SchemeStrategist, "campaign": CampaignStrategist, "grand": GrandStrategist}


def create(name, **options):
    if name not in REGISTRY:
        raise ValueError(f"知らない軍師です: {name}（使えるもの: {', '.join(REGISTRY)}）")
    return REGISTRY[name](**options)

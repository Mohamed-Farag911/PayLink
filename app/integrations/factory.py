from app.integrations.aquaco import AquaCoAdapter
from app.integrations.electroco_v2 import ElectroCoV2Adapter
from app.integrations.topupnet import TopUpNetAdapter


class BillerAdapterFactory:
    """Factory/registry keeps protocol-specific clients out of payment processing."""

    _registry = {
        "electroco_v2": ElectroCoV2Adapter,
        "aquaco_soap": AquaCoAdapter,
        "topupnet_async": TopUpNetAdapter,
    }

    @classmethod
    def create(cls, adapter_key: str):
        try:
            adapter_class = cls._registry[adapter_key]
        except KeyError as exc:
            raise ValueError(f"No adapter registered for '{adapter_key}'") from exc
        return adapter_class()

    @classmethod
    def register(cls, adapter_key: str, adapter_class) -> None:
        cls._registry[adapter_key] = adapter_class

    @classmethod
    def registered_keys(cls) -> list[str]:
        return sorted(cls._registry)

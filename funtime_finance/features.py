"""Local extension point for future editions. No licensing or networking."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Edition:
    name: str = 'Local'
    capabilities: frozenset[str] = frozenset({'ledger','inventory','recipes','production','analytics','log_templates','export'})

    def supports(self,feature: str) -> bool:
        return feature in self.capabilities

CURRENT_EDITION = Edition()

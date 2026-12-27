"""Both screening and final fights must use the same validated native revision."""

from enum import Enum
from .market_effects import digest
from .market_thresholds import BUILD


class Native(Enum):
    ARCHIVE = ("m51/simc", BUILD)
    DROPS = (
        "m69/scoped",
        "acde947464cb307004c8e58128a89e513e02bdbc7c16bb2eef3756854e758771",
    )
    ENCHANTS = (
        "m70/simc",
        "8296b7d978824772d3c218d36038adc358403fb8df8103028395d29e1b815e8e",
    )

    def executable(self, root):
        return root / self.value[0] / "engine/simc"

    def verify(self, binary):
        if digest(binary) != self.value[1]:
            raise ValueError("wrong binary")
        return self.value[1]

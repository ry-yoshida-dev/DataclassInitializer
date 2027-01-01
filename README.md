# DataclassInitializer

## Overview

Build dataclass instances from configuration dictionaries or OmegaConf `DictConfig`. Validates config keys, resolves defaults, and converts values for nested dataclasses, `Enum`, `Literal`, `Optional`, `list`, and `tuple`, including those containers and dataclasses inside one another and in unions such as `Settings | None` or `tuple[int, ...] | None`. When a union has several dataclasses or containers, a value that already matches one is kept; otherwise the one its contents fit is built, and a `ValueError` is raised if none fits or several give different values. A value no `Enum` of a union has a member for is left to the other types of the union, such as the integer 5 in `Level | int`. A boolean is refused where an integer is declared.

## Installation

Requires Python 3.11+.

```bash
git clone https://github.com/ry-yoshida/DataclassInitializer.git
cd DataclassInitializer
pip install .
```

## Usage

```python
from dataclasses import dataclass
from enum import Enum
from typing import Literal, Optional

from dataclass_initializer import DataclassInitializer


class Mode(Enum):
    FAST = "fast"
    SLOW = "slow"


@dataclass
class Nested:
    x: int
    y: str


@dataclass
class Config:
    name: str
    mode: Mode  # str in config → Enum member
    level: Literal["low", "high"]
    optional: Optional[int]
    nested: Nested


cfg = {
    "name": "my_app",
    "mode": "fast",
    "level": "high",
    "optional": 42,
    "nested": {"x": 1, "y": "hello"},
}

obj = DataclassInitializer.build(Config, cfg)
# Config(name='my_app', mode=Mode.FAST, level='high', optional=42, nested=Nested(x=1, y='hello'))
```

`cfg` may also be an OmegaConf `DictConfig`.

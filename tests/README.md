# tests

## Overview

pytest suite for `DataclassInitializer`.

## Components

| Component | Description |
|-----------|-------------|
| [test_field_types.py](./test_field_types.py) | Tests for `Any`, enums in unions, bare containers, other classes, and fields outside the constructor. |
| [test_generic_fields.py](./test_generic_fields.py) | Tests for fields typed by TypeVars, which subclasses bind. |
| [test_initializer.py](./test_initializer.py) | Tests for supported field types, defaults, nesting, generics, and error cases. |

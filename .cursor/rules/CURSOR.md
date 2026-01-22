---
description: Python 3.10 coding standards with type annotations, mypy, and pylint
alwaysApply: true
---

# Python Coding Standards

## Python Version

- **Use Python 3.10** for all code
- Ensure compatibility with Python 3.10 features and syntax
- Avoid using features introduced in Python 3.11+

## Type Annotations

- **Always use type annotations** for function parameters, return types, and class attributes
- Use `typing` module for complex types (e.g., `List`, `Dict`, `Optional`, `Union`)
- Use `from __future__ import annotations` for forward references if needed
- Annotate all function signatures, class methods, and module-level variables

### Examples

```python
# ✅ GOOD
def process_data(items: list[str], config: dict[str, Any]) -> int:
    """Process items and return count."""
    return len(items)

class DataHandler:
    def __init__(self, name: str, timeout: int = 30) -> None:
        self.name: str = name
        self.timeout: int = timeout
    
    async def fetch(self, url: str) -> dict[str, Any] | None:
        """Fetch data from URL."""
        # implementation
        pass

# ❌ BAD
def process_data(items, config):
    return len(items)
```

## Code Quality Tools

### mypy

- **Run mypy** on all Python files before committing
- Fix all type errors reported by mypy
- Use `# type: ignore` comments sparingly and only with justification
- Configure mypy in `pyproject.toml` with appropriate strictness settings

### pylint

- **Run pylint** on all Python files before committing
- Address all pylint warnings and errors
- Follow pylint's code quality recommendations
- Configure pylint in `pyproject.toml` with project-specific settings

## Best Practices

- Use type hints for better IDE support and static analysis
- Run both `mypy` and `pylint` as part of the development workflow
- Ensure code passes both tools before submitting changes
- Keep type annotations up-to-date when refactoring code

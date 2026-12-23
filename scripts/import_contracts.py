"""Custom `import-linter` contract: what a `domain` package may import.

A `forbidden` contract needs the list of third parties, and a new dependency would slip
through it. This one lists what is allowed instead.
"""

import sys
from typing import Any

from grimp import ImportGraph
from importlinter import Contract, ContractCheck, output

SHARED_DOMAIN = "shared.domain"


def _is_within(module: str, package: str) -> bool:
    return module == package or module.startswith(f"{package}.")


class DomainPurityContract(Contract):
    """`<root>.<module>.domain` imports only the standard library, itself and `shared.domain`."""

    def check(self, graph: ImportGraph, verbose: bool, **kwargs: Any) -> ContractCheck:
        violations = []
        for root in self.session_options["root_packages"]:
            for module in sorted(graph.modules):
                parts = module.split(".")
                if parts[0] != root or parts[2:3] != ["domain"]:
                    continue
                allowed = (".".join(parts[:3]), f"{root}.{SHARED_DOMAIN}")
                for imported in sorted(graph.find_modules_directly_imported_by(module)):
                    if imported.split(".")[0] in sys.stdlib_module_names or any(
                        _is_within(imported, package) for package in allowed
                    ):
                        continue
                    violations += [
                        f"{module} -> {imported} (l.{detail['line_number']})"
                        for detail in graph.get_import_details(importer=module, imported=imported)
                    ]
        return ContractCheck(kept=not violations, metadata={"violations": violations})

    def render_broken_contract(self, check: ContractCheck) -> None:
        for violation in check.metadata["violations"]:
            output.print_error(f"- {violation}")

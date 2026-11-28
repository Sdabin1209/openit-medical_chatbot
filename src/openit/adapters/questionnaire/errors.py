"""Contract problems found while loading questionnaire files."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ContractProblem:
    file: str
    location: str
    message: str

    def __str__(self) -> str:
        return f"{self.file}: {self.location}: {self.message}"


class QuestionnaireContractError(ValueError):
    """Raised when a questionnaire file breaks the contract; carries every problem found."""

    def __init__(self, problems: tuple[ContractProblem, ...]) -> None:
        self.problems = problems
        super().__init__("\n".join(str(problem) for problem in problems))

"""The rules a visitor can change on the Rules page, and the policy they turn into."""
import re
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

Kind = Literal["AADHAAR", "PAN", "PHONE", "EMAIL", "NAME", "UPI", "CARD", "ACCOUNT", "PASSPORT", "SECRET"]
_ALL = ["AADHAAR", "PAN", "PHONE", "EMAIL", "NAME", "UPI", "CARD", "ACCOUNT", "PASSPORT", "SECRET"]
_ADDRESS = re.compile(r"(?:[a-z0-9._%+\-]+)?@[a-z0-9\-]+(?:\.[a-z0-9\-]+)+")


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hide: list[Kind] = Field(default_factory=lambda: list(_ALL), min_length=1, max_length=10)
    loan_gets_pan: StrictBool = True
    search_gets_names: StrictBool = False
    email_may_send: list[Kind] = Field(default_factory=lambda: ["PAN", "NAME", "PHONE", "EMAIL"], max_length=10)
    approved: list[str] = Field(default_factory=lambda: ["@mybank.example"], max_length=10)
    new_receiver: Literal["ask", "keep"] = "ask"

    @field_validator("hide", "email_may_send")
    @classmethod
    def in_order(cls, kinds):
        return [kind for kind in _ALL if kind in kinds]

    @field_validator("approved")
    @classmethod
    def addresses(cls, entries):
        tidy = list(dict.fromkeys(entry.strip().lower() for entry in entries))
        if not all(len(entry) <= 100 and _ADDRESS.fullmatch(entry) for entry in tidy):
            raise ValueError("Write an address such as ca@example.com, or a whole domain such as @mybank.example.")
        return tidy

    def policy(self):
        """The same settings a developer would write in a file."""
        def hidden(kinds):  # a tool rule can only name what is hidden in the first place
            return [kind for kind in kinds if kind in self.hide]

        return {
            "extends": "dpdp",
            "name": "my-rules",
            "find": self.hide,
            "tools": {
                "check_loan": hidden(["PAN"]) if self.loan_gets_pan else [],
                "web_search": hidden(["NAME"]) if self.search_gets_names else [],
                "open_page": [],
                "send_email": {
                    "data": hidden(self.email_may_send),
                    "receiver": "to",
                    # An empty list would be refused. This one matches nobody.
                    "only_to": self.approved or ["@nobody.invalid"],
                    "otherwise": self.new_receiver,
                },
            },
            "keep_log_after_delete": False,
            "keep_values_days": 1,
            "keep_log_days": 1,
        }

    def file(self):
        return yaml.dump(self.policy(), Dumper=_Tidy, sort_keys=False, allow_unicode=True, width=60)


class _Tidy(yaml.SafeDumper):
    """Short lists on one line."""

    def ignore_aliases(self, data):
        return True


_Tidy.add_representer(list, lambda dumper, data: dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=True))

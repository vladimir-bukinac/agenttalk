# Classification comparison

Each cell is subtype / known refusal / one-call answer; None means unknown.

| Form | Calls | Output | Exit | c6fcd0b3 | 0464c5e9 | patched |
| --- | ---: | --- | ---: | --- | --- | --- |
| Windows Codex | 1 | unknown recipient | 1 | required_write_unknown / - / None | required_write_unknown / unknown_recipient / True | required_write_unknown / unknown_recipient / True |
| Windows Codex | 1 | unknown recipient | 2 | required_write_unknown / unknown_recipient / None | required_write_unknown / unknown_recipient / True | required_write_unknown / unknown_recipient / True |
| Windows Codex | 1 | empty body | 1 | required_write_unknown / - / None | required_write_unknown / empty_body / True | required_write_unknown / empty_body / True |
| Windows Codex | 1 | empty body | 2 | required_write_unknown / empty_body / None | required_write_unknown / empty_body / True | required_write_unknown / empty_body / True |
| Windows Codex | 1 | disk full | 1 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / True |
| Windows Codex | 1 | disk full | 2 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / True |
| Windows Codex | 1 | already answered | 1 | required_write_unknown / - / None | operator_question_settled / - / True | operator_question_settled / - / True |
| Windows Codex | 1 | already answered | 2 | operator_question_settled / - / None | operator_question_settled / - / True | operator_question_settled / - / True |
| Windows Codex | 2 | unknown recipient | 1 | required_write_unknown / - / None | required_write_unknown / unknown_recipient / False | required_write_unknown / - / False |
| Windows Codex | 2 | unknown recipient | 2 | required_write_unknown / unknown_recipient / None | required_write_unknown / unknown_recipient / False | required_write_unknown / - / False |
| Windows Codex | 2 | empty body | 1 | required_write_unknown / - / None | required_write_unknown / empty_body / False | required_write_unknown / - / False |
| Windows Codex | 2 | empty body | 2 | required_write_unknown / empty_body / None | required_write_unknown / empty_body / False | required_write_unknown / - / False |
| Windows Codex | 2 | disk full | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / False |
| Windows Codex | 2 | disk full | 2 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / False |
| Windows Codex | 2 | already answered | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / False |
| Windows Codex | 2 | already answered | 2 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / False |
| Unix pwsh | 1 | unknown recipient | 1 | required_write_unknown / - / None | required_write_unknown / unknown_recipient / True | required_write_unknown / - / None |
| Unix pwsh | 1 | unknown recipient | 2 | required_write_unknown / unknown_recipient / None | required_write_unknown / unknown_recipient / True | required_write_unknown / unknown_recipient / None |
| Unix pwsh | 1 | empty body | 1 | required_write_unknown / - / None | required_write_unknown / empty_body / True | required_write_unknown / - / None |
| Unix pwsh | 1 | empty body | 2 | required_write_unknown / empty_body / None | required_write_unknown / empty_body / True | required_write_unknown / empty_body / None |
| Unix pwsh | 1 | disk full | 1 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| Unix pwsh | 1 | disk full | 2 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| Unix pwsh | 1 | already answered | 1 | required_write_unknown / - / None | operator_question_settled / - / True | required_write_unknown / - / None |
| Unix pwsh | 1 | already answered | 2 | operator_question_settled / - / None | operator_question_settled / - / True | operator_question_settled / - / None |
| Unix pwsh | 2 | unknown recipient | 1 | required_write_unknown / - / None | required_write_unknown / unknown_recipient / False | required_write_unknown / - / None |
| Unix pwsh | 2 | unknown recipient | 2 | required_write_unknown / unknown_recipient / None | required_write_unknown / unknown_recipient / False | required_write_unknown / unknown_recipient / None |
| Unix pwsh | 2 | empty body | 1 | required_write_unknown / - / None | required_write_unknown / empty_body / False | required_write_unknown / - / None |
| Unix pwsh | 2 | empty body | 2 | required_write_unknown / empty_body / None | required_write_unknown / empty_body / False | required_write_unknown / empty_body / None |
| Unix pwsh | 2 | disk full | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| Unix pwsh | 2 | disk full | 2 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| Unix pwsh | 2 | already answered | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| Unix pwsh | 2 | already answered | 2 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| direct | 1 | unknown recipient | 1 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| direct | 1 | unknown recipient | 2 | required_write_unknown / unknown_recipient / None | required_write_unknown / unknown_recipient / True | required_write_unknown / unknown_recipient / None |
| direct | 1 | empty body | 1 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| direct | 1 | empty body | 2 | required_write_unknown / empty_body / None | required_write_unknown / empty_body / True | required_write_unknown / empty_body / None |
| direct | 1 | disk full | 1 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| direct | 1 | disk full | 2 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| direct | 1 | already answered | 1 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| direct | 1 | already answered | 2 | operator_question_settled / - / None | operator_question_settled / - / True | operator_question_settled / - / None |
| direct | 2 | unknown recipient | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| direct | 2 | unknown recipient | 2 | required_write_unknown / unknown_recipient / None | required_write_unknown / unknown_recipient / False | required_write_unknown / unknown_recipient / None |
| direct | 2 | empty body | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| direct | 2 | empty body | 2 | required_write_unknown / empty_body / None | required_write_unknown / empty_body / False | required_write_unknown / empty_body / None |
| direct | 2 | disk full | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| direct | 2 | disk full | 2 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| direct | 2 | already answered | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| direct | 2 | already answered | 2 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| Windows-shaped Claude | 1 | unknown recipient | 1 | required_write_unknown / - / None | required_write_unknown / unknown_recipient / True | required_write_unknown / - / None |
| Windows-shaped Claude | 1 | unknown recipient | 2 | required_write_unknown / unknown_recipient / None | required_write_unknown / unknown_recipient / True | required_write_unknown / unknown_recipient / None |
| Windows-shaped Claude | 1 | empty body | 1 | required_write_unknown / - / None | required_write_unknown / empty_body / True | required_write_unknown / - / None |
| Windows-shaped Claude | 1 | empty body | 2 | required_write_unknown / empty_body / None | required_write_unknown / empty_body / True | required_write_unknown / empty_body / None |
| Windows-shaped Claude | 1 | disk full | 1 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| Windows-shaped Claude | 1 | disk full | 2 | required_write_unknown / - / None | required_write_unknown / - / True | required_write_unknown / - / None |
| Windows-shaped Claude | 1 | already answered | 1 | required_write_unknown / - / None | operator_question_settled / - / True | required_write_unknown / - / None |
| Windows-shaped Claude | 1 | already answered | 2 | operator_question_settled / - / None | operator_question_settled / - / True | operator_question_settled / - / None |
| Windows-shaped Claude | 2 | unknown recipient | 1 | required_write_unknown / - / None | required_write_unknown / unknown_recipient / False | required_write_unknown / - / None |
| Windows-shaped Claude | 2 | unknown recipient | 2 | required_write_unknown / unknown_recipient / None | required_write_unknown / unknown_recipient / False | required_write_unknown / unknown_recipient / None |
| Windows-shaped Claude | 2 | empty body | 1 | required_write_unknown / - / None | required_write_unknown / empty_body / False | required_write_unknown / - / None |
| Windows-shaped Claude | 2 | empty body | 2 | required_write_unknown / empty_body / None | required_write_unknown / empty_body / False | required_write_unknown / empty_body / None |
| Windows-shaped Claude | 2 | disk full | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| Windows-shaped Claude | 2 | disk full | 2 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| Windows-shaped Claude | 2 | already answered | 1 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |
| Windows-shaped Claude | 2 | already answered | 2 | required_write_unknown / - / None | required_write_unknown / - / False | required_write_unknown / - / None |

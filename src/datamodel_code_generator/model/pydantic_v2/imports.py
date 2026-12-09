"""Import definitions for Pydantic v2 types.

Provides pre-defined Import objects for Pydantic v2 types (ConfigDict, AwareDatetime, etc.).
"""

from __future__ import annotations

from datamodel_code_generator._requirements import form_path
from datamodel_code_generator.imports import Import
from datamodel_code_generator.model import _pydantic_imports

IMPORT_BASE_MODEL = Import.from_full_path("pydantic.BaseModel")
IMPORT_CONFIG_DICT = Import.from_full_path("pydantic.ConfigDict")
IMPORT_ALIAS_CHOICES = Import.from_full_path("pydantic.AliasChoices")
IMPORT_ALIAS_GENERATOR_TO_CAMEL = Import.from_full_path("pydantic.alias_generators.to_camel")
IMPORT_ALIAS_GENERATOR_TO_PASCAL = Import.from_full_path("pydantic.alias_generators.to_pascal")
IMPORT_ALIAS_GENERATOR_TO_SNAKE = Import.from_full_path("pydantic.alias_generators.to_snake")
IMPORT_AWARE_DATETIME = _pydantic_imports.IMPORT_AWARE_DATETIME
IMPORT_NAIVE_DATETIME = _pydantic_imports.IMPORT_NAIVE_DATETIME
IMPORT_PAST_DATETIME = _pydantic_imports.IMPORT_PAST_DATETIME
IMPORT_FUTURE_DATETIME = _pydantic_imports.IMPORT_FUTURE_DATETIME
IMPORT_PAST_DATE = _pydantic_imports.IMPORT_PAST_DATE
IMPORT_FUTURE_DATE = _pydantic_imports.IMPORT_FUTURE_DATE
IMPORT_BASE64BYTES = Import.from_full_path("pydantic.Base64Bytes")
IMPORT_BASE64STR = Import.from_full_path("pydantic.Base64Str")
IMPORT_BASE64_ENCODER = Import.from_full_path("pydantic.Base64Encoder")
IMPORT_ENCODED_BYTES = Import.from_full_path("pydantic.EncodedBytes")
IMPORT_ENCODED_STR = Import.from_full_path("pydantic.EncodedStr")
IMPORT_SERIALIZE_AS_ANY = Import.from_full_path("pydantic.SerializeAsAny")
IMPORT_MISSING = Import.from_full_path("pydantic.experimental.missing_sentinel.MISSING")
IMPORT_PYDANTIC_MISSING = Import.from_full_path(form_path("pydantic.missing_sentinel"))
IMPORT_PYDANTIC_DATACLASS = Import.from_full_path("pydantic.dataclasses.dataclass")
IMPORT_ROOT_MODEL = Import.from_full_path("pydantic.RootModel")
IMPORT_FIELD_VALIDATOR = Import.from_full_path("pydantic.field_validator")
IMPORT_MODEL_VALIDATOR = Import.from_full_path("pydantic.model_validator")
IMPORT_TYPE_ADAPTER = Import.from_full_path("pydantic.TypeAdapter")
IMPORT_VALIDATION_INFO = Import.from_full_path("pydantic.ValidationInfo")
IMPORT_VALIDATOR_FUNCTION_WRAP_HANDLER = Import.from_full_path("pydantic.ValidatorFunctionWrapHandler")

# Shared Pydantic type imports (moved from model/pydantic/imports.py)
IMPORT_CONSTR = _pydantic_imports.IMPORT_CONSTR
IMPORT_STRING_CONSTRAINTS = _pydantic_imports.IMPORT_STRING_CONSTRAINTS
IMPORT_CONINT = _pydantic_imports.IMPORT_CONINT
IMPORT_CONFLOAT = _pydantic_imports.IMPORT_CONFLOAT
IMPORT_CONDECIMAL = _pydantic_imports.IMPORT_CONDECIMAL
IMPORT_CONBYTES = _pydantic_imports.IMPORT_CONBYTES
IMPORT_MULTIPLE_OF = Import.from_full_path("annotated_types.MultipleOf")
IMPORT_POSITIVE_INT = _pydantic_imports.IMPORT_POSITIVE_INT
IMPORT_NEGATIVE_INT = _pydantic_imports.IMPORT_NEGATIVE_INT
IMPORT_NON_POSITIVE_INT = _pydantic_imports.IMPORT_NON_POSITIVE_INT
IMPORT_NON_NEGATIVE_INT = _pydantic_imports.IMPORT_NON_NEGATIVE_INT
IMPORT_POSITIVE_FLOAT = _pydantic_imports.IMPORT_POSITIVE_FLOAT
IMPORT_NEGATIVE_FLOAT = _pydantic_imports.IMPORT_NEGATIVE_FLOAT
IMPORT_NON_NEGATIVE_FLOAT = _pydantic_imports.IMPORT_NON_NEGATIVE_FLOAT
IMPORT_NON_POSITIVE_FLOAT = _pydantic_imports.IMPORT_NON_POSITIVE_FLOAT
IMPORT_SECRET_STR = Import.from_full_path("pydantic.SecretStr")
IMPORT_EMAIL_STR = Import.from_full_path("pydantic.EmailStr")
IMPORT_UUID1 = Import.from_full_path("pydantic.UUID1")
IMPORT_UUID3 = Import.from_full_path("pydantic.UUID3")
IMPORT_UUID4 = Import.from_full_path("pydantic.UUID4")
IMPORT_UUID5 = Import.from_full_path("pydantic.UUID5")
IMPORT_UUID6 = Import.from_full_path("pydantic.UUID6")
IMPORT_UUID7 = Import.from_full_path("pydantic.UUID7")
IMPORT_UUID8 = Import.from_full_path("pydantic.UUID8")
IMPORT_ANYURL = _pydantic_imports.IMPORT_ANYURL
IMPORT_IPV4ADDRESS = Import.from_full_path("ipaddress.IPv4Address")
IMPORT_IPV6ADDRESS = Import.from_full_path("ipaddress.IPv6Address")
IMPORT_IPV4NETWORKS = Import.from_full_path("ipaddress.IPv4Network")
IMPORT_IPV6NETWORKS = Import.from_full_path("ipaddress.IPv6Network")
IMPORT_FIELD = _pydantic_imports.IMPORT_FIELD
IMPORT_STRICT_INT = _pydantic_imports.IMPORT_STRICT_INT
IMPORT_STRICT_FLOAT = _pydantic_imports.IMPORT_STRICT_FLOAT
IMPORT_STRICT_STR = _pydantic_imports.IMPORT_STRICT_STR
IMPORT_STRICT_BOOL = _pydantic_imports.IMPORT_STRICT_BOOL
IMPORT_STRICT_BYTES = _pydantic_imports.IMPORT_STRICT_BYTES
IMPORT_STRICT = Import.from_full_path("pydantic.Strict")

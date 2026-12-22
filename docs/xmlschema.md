# 🧾 Generate from XML Schema

Generate Python models from W3C XML Schema documents (`.xsd`).

!!! warning "Experimental"
    XML Schema input support is experimental and may change as real-world usage is validated.

## 🚀 Quick Start

```bash
datamodel-codegen \
    --input purchase_order.xsd \
    --input-file-type xmlschema \
    --output-model-type pydantic_v2.BaseModel \
    --output model.py
```

## 📝 Example

**purchase_order.xsd**
```xml
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="purchaseOrder" type="PurchaseOrder"/>

  <xs:complexType name="PurchaseOrder">
    <xs:sequence>
      <xs:element name="id" type="xs:string"/>
      <xs:element name="total" type="xs:decimal"/>
    </xs:sequence>
  </xs:complexType>
</xs:schema>
```

**✨ Generated model.py**
```python
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel


class PurchaseOrder(BaseModel):
    id: str
    total: Decimal
```

## Supported XML Schema Versions

The XML Schema parser supports XML Schema 1.0 and selected XML Schema 1.1 constructs.
Use `--schema-version auto` to detect the version from versioning attributes and XSD
1.1 constructs, or pass `--schema-version 1.0` / `--schema-version 1.1` explicitly.

## Supported XML Schema Features

The XML Schema parser converts XSD into the JSON Schema shape used by the normal
model-generation pipeline. It supports the constructs needed to generate Python
model definitions:

| XSD construct | Model generation behavior |
|---------------|---------------------------|
| Built-in simple types | Maps XML Schema scalar types to Python scalar types |
| `xs:complexType` | Generates a Python model class |
| `xs:simpleType` restrictions | Generates constrained scalar fields where possible |
| `xs:sequence`, `xs:choice`, `xs:all` | Generates fields from model particles |
| `minOccurs`, `maxOccurs`, `nillable` | Preserves optionality, lists, and nullability |
| Attributes | Generates model fields for XML attributes |
| `default` values | Writes a default in the type its field is written as: a date, time, dateTime or dayTimeDuration default is the Python object for a field of that type, also as a member of a union, and the text as the schema writes it for a field written as `str` (dataclass and msgspec output, `--type-mappings`, `--type-overrides`), also as a member of a union without that type |
| `xs:include`, `xs:import`, `xs:redefine`, `xs:override` | Resolves local schema composition |
| Namespaces | Uses namespace context to avoid name collisions |
| Substitution groups and wildcards | Generates compatible model shapes where possible |

## Limitations

The XML Schema input type is for generating Python model definitions. It does not
implement XML parsing, XML serialization, or runtime XML validation.

Generated Pydantic v2 `pattern` constraints for a single `xs:pattern` facet are
anchored at both ends (`\A(?:...)$`) with unescaped XSD literal `^` and `$` outside
character classes escaped (`\^`, `\$`) so they match the whole value while staying on
Pydantic's default Rust regex engine (compatible with `--untrusted-input` and
`--target-pydantic-version 2`) and `msgspec.Meta`. Under Pydantic's default Rust
`regex` engine, `\A(?:...)$` rejects a trailing `\n`; under Python's `re` engine
(`msgspec.Meta` or models where another field selects `regex_engine="python-re"`), `$`
matches before a trailing `\n`. Constraints that combine distinct
facets in the same restriction, or inherited and derived facets, read `^` and `$` as the
same literals. They require **Pydantic 2.8 or later in
the environment that runs the generated code**, for every `--target-pydantic-version`
including `2`. These constraints use compiled
Python regular expressions to preserve full-value matching and inherited restrictions,
including when a generated type alias is used directly with `TypeAdapter`.
[Pydantic 2.8 added support for compiled patterns](https://pydantic.dev/articles/pydantic-v2-8-release#respect-regex-flags-in-constrained-string-validation).
This does not add generated validators or change the Pydantic requirement for other
XSD inputs or input formats. Upgrading only the environment that runs
datamodel-code-generator does not upgrade the generated code's runtime.

Python properties use XML local names. An element declared more than once in a
content model that can hold it more than once (twice in a `sequence`, in a group
used twice, as a `ref` beside a local declaration, or redeclared in an
`xs:extension` of a complex type that already declares the same element) is one
list field that holds every value, with the bounds the declarations add up to,
as for one declaration with `minOccurs` and `maxOccurs`. When an `xs:extension`
redeclares a base element, the derived model folds the base chain's elements,
attributes, open content, and mixed content into one flat class rather than
subclassing the base class. Its item class is named as for `maxOccurs`
(`AddrItem` for an anonymous type of `addr`). Declarations in different branches
of a `choice` are alternatives: the field holds as many values as the largest
branch, so it stays a single-value field when each branch holds one. Distinct XML
names with one local name,
such as an element and attribute named `code`, or elements named `code` in
different namespaces, share one property that keeps the last declaration.

A name without a prefix in `ref`, `type`, `base`, `itemType`, `memberTypes` or
`substitutionGroup` is in the default namespace declared where it is written
(`xmlns="..."`). Where none is declared, or `xmlns=""` undeclares it, the name is
in no namespace, and a name in no namespace that only one other namespace declares
is read as that one. In a schema document included without a targetNamespace, such
a name is in the including schema's target namespace.

## 📖 See Also

- 🖥️ [CLI Reference](cli-reference/index.md) - Complete CLI options reference
- 📊 [Supported Data Types](supported-data-types.md) - Data type support details
- 📋 [Generate from JSON Schema](jsonschema.md) - JSON Schema input documentation

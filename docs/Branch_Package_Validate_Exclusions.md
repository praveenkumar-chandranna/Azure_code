# Branch_Package_Validate — What Gets Excluded & Why

## Overview

`Branch_Package_Validate.yml` enumerates **ALL** files in `force-app/` from the selected
branch/tag. Two layers of exclusion are applied before the final `package.xml` is deployed,
purely to stay under the **Salesforce Metadata API 10,000 zip entry limit**.

---

## Layer 1 — File Enumeration Filter (`filter_files.py`)

Applied during the **"Enumerate All force-app Files"** step via `/tmp/filter_files.py`.
Filters files **before** `gen_artifacts.py` even sees them.

### 1a. Entire `objectTranslations/` folder

| What | `force-app/main/default/objectTranslations/**` |
|---|---|
| Why excluded | Every translated field for every standard object generates a separate file. Hundreds of files for no deployment value in most releases. |
| Metadata type | `CustomObjectTranslation` |
| Impact | Translation overrides are NOT validated or deployed. |

### 1b. Standard object sub-folders under `objects/`

Excluded only when the object name has **no custom suffix** (`__c`, `__mdt`, `__e`, `__b`, `__x`).
Custom objects (e.g. `Beat__c`, `MyObj__mdt`) are **NOT excluded**.

| Sub-folder | Metadata Type | Example path excluded |
|---|---|---|
| `fields/` | `CustomField` | `objects/Account/fields/AccountNumber.field-meta.xml` |
| `listViews/` | `ListView` | `objects/Account/listViews/AllAccounts.listView-meta.xml` |
| `recordTypes/` | `RecordType` | `objects/Case/recordTypes/Standard.recordType-meta.xml` |
| `compactLayouts/` | `CompactLayout` | `objects/Contact/compactLayouts/Default.compactLayout-meta.xml` |
| `fieldSets/` | `FieldSet` | `objects/Lead/fieldSets/MyFieldSet.fieldSet-meta.xml` |
| `businessProcesses/` | `BusinessProcess` | `objects/Opportunity/businessProcesses/Default.businessProcess-meta.xml` |
| `webLinks/` | `WebLink` | `objects/Account/webLinks/MyLink.webLink-meta.xml` |
| `sharingReasons/` | `SharingReason` | `objects/Case/sharingReasons/Default.sharingReason-meta.xml` |
| `indexes/` | `Index` | `objects/Account/indexes/MyIndex.index-meta.xml` |
| `validationRules/` | `ValidationRule` | `objects/Account/validationRules/Required.validationRule-meta.xml` |

> Standard objects affected: `Account`, `AgentWork`, `Asset`, `AccountBrand`, `Case`,
> `Contact`, `Lead`, `Opportunity`, `Order`, `Task`, `Event`, and all other
> non-custom Salesforce standard objects present in `force-app/`.

---

## Layer 2 — package.xml Post-Processing (`strip_std_obj.py`)

Applied during the **"Strip Standard Object Sub-Types from package.xml"** step via
`/tmp/strip_std_obj.py`. Runs **after** `gen_artifacts.py` generates the package.xml.
Removes any members that slipped through Layer 1 or were added by gen_artifacts.py directly.

### 2a. Standard object members for sub-types

Same 10 metadata types as Layer 1. Any `<members>` entry where the object name has no
custom suffix is removed from the `<types>` block. If the entire `<types>` block becomes
empty after removal, the block itself is removed.

| Metadata Type | Member pattern removed (standard) | Member pattern kept (custom) |
|---|---|---|
| `CustomField` | `Account.AccountNumber` | `Beat__c.Beat_Code__c` |
| `ListView` | `Case.AllCases` | `MyObj__c.MyView` |
| `RecordType` | `Opportunity.Standard` | `MyObj__c.MyRT` |
| `CompactLayout` | `Contact.Default` | `MyObj__c.MyCL` |
| `FieldSet` | `Lead.MyFS` | `MyObj__c.MyFS` |
| `BusinessProcess` | `Opportunity.Default` | `MyObj__c.MyBP` |
| `WebLink` | `Account.MyLink` | `MyObj__c.MyLink` |
| `SharingReason` | `Case.Default` | `MyObj__c.MySR` |
| `Index` | `Account.MyIdx` | `MyObj__c.MyIdx` |
| `ValidationRule` | `Account.Required` | `MyObj__c.Required` |

### 2b. `CustomObjectTranslation` — entire type block removed

All `<types>` blocks with `<name>CustomObjectTranslation</name>` are removed entirely,
regardless of whether the object is standard or custom.

| What | All `CustomObjectTranslation` members |
|---|---|
| Why excluded | Translations are not part of functional deployments; they bloat the zip significantly. |

---

## What Is NOT Excluded (Always Included)

- All **custom object** sub-types (`__c`, `__mdt`, `__e`, `__b`, `__x`) — fields, record types, validation rules, etc.
- `ApexClass`, `ApexTrigger`, `ApexPage`, `ApexComponent`
- `Flow`, `FlowDefinition`
- `LightningComponentBundle`, `AuraDefinitionBundle`
- `CustomObject` definition itself (standard or custom)
- `Layout`, `Profile`, `PermissionSet`, `PermissionSetGroup`
- `StaticResource`, `CustomLabel`, `CustomMetadata`
- All other metadata types not listed above

---

## Root Cause

The repo contains **13,000+ files** in `force-app/`. Standard objects like `Account`,
`AgentWork`, `Asset` etc. each have hundreds of fields already deployed to every org.
Including them generates **11,626 zip entries** which exceeds the Metadata API hard limit of
**10,000 entries per deployment**.

---

## Proposed Fix

Replace the full `find force-app/` enumeration with a **git diff between two branches**
(same approach as `PR_Validation.yml`). This would:

- Deploy only what **actually changed** between branches
- Eliminate the zip limit problem entirely
- Remove the need for both Layer 1 and Layer 2 exclusions
- Make `Branch_Package_Validate` and `PR_Validation` deploy the **same component set**

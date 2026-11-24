# Data licensing, attribution and availability

## Software and contributors

MIT is the proposed licence for the software and fabricated synthetic examples. Copyright ownership is expected to remain with The Productivity Institute. Both arrangements are subject to institutional confirmation; [LICENSE](../LICENSE) records proposed terms and does not grant an operative software licence. [Authors](../AUTHORS.md) records the developers, current maintainer and institutional affiliation. Source data retain their separate terms below.

Dependencies retain their own licences and notices; see [third-party notices](../THIRD_PARTY_NOTICES.md). No dependency binaries are bundled. Software terms are separate from source-data terms.

## Included source data

The sole public input bundle, [official-20261122](../data/public_inputs/official-20261122/), contains **nine prepared statistical tables and two supplied geographical lookups**. Original Excel/ZIP workbooks, real Orbis patents, GtR allocation tables, published score panels and restricted reference-fit payloads are excluded. Its [manifest](../data/public_inputs/official-20261122/input_manifest.json) and provenance records identify exact contents, vintages and hashes. Data preparation and download routes are in [the source guide](input_preparation.md).

The recorded provider reuse routes for covered published statistics are:

| Provider | Terms | Attribution |
|---|---|---|
| ONS | [ONS terms and conditions](https://www.ons.gov.uk/help/terms-conditions), with third-party exceptions | Source: Office for National Statistics. |
| Nomis APS | [Nomis copyright terms](https://www.nomisweb.co.uk/home/copyright.asp) for covered ONS material | Source: Office for National Statistics, via Nomis. |
| NISRA LFS and NI ASHE | [NISRA Crown copyright terms](https://www.nisra.gov.uk/crown-copyright), with third-party and mapping exceptions | Source: NISRA; website: www.nisra.gov.uk. |

Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).

Retain the dataset name, source link, edition and project transformations alongside these acknowledgements. Business, productivity, population, housing and migration use ONS sources; earnings use ONS/NISRA ASHE; GB labour uses ONS APS via Nomis; NI labour uses NISRA LFS. UK population source notes also acknowledge NRS and NISRA. The provider terms were recorded on 21 November 2026; source-specific exceptions remain applicable.

The CSVs are project-prepared extracts and derived rates, rather than new official statistical releases. No provider endorsement is implied. OGL excludes specified material such as personal data and unlicensed third-party rights; it does not settle ownership of project code or the permissions for the supplied lookups. No map geometry is bundled.

## Geographical lookups

Both geographical lookups are included unchanged for private release-candidate review. Public redistribution remains subject to final source-data and institutional confirmation; statistical OGL notices alone do not establish rights to other geographical products.

William Sarsfield supplied the updated membership mapping on **8 September 2026**, including Sheffield and Barnsley codes. The packaged 2025 lookup is byte-identical to that mapping; [geographical provenance](input_preparation.md#geographical-provenance) records the checksum and distinguishes it from the separate 2023 LAD / 2021 ITL dictionary. Exact original official download versions are not recorded in this repository. No private correspondence is included.

The current best-supported source identifications are the following ONS products. These are **probable sources, subject to William's confirmation**, rather than a confirmed account of his preparation process:

- [April 2025 LAD to January 2025 LAU1/ITL lookup](https://www.data.gov.uk/dataset/290ca0ac-dc62-4b9a-a5f3-6065e46d7138/local-authority-district-april-2025-to-lau1-to-itl3-to-itl2-to-itl1-january-2025-lookup-in-the-): probable ITL source for the supplied 2025 memberships.
- [May 2025 LAD to Combined Authority lookup](https://www.data.gov.uk/dataset/b41b9490-ff42-42e6-a12d-60bc4672c10f/local-authority-district-to-combined-authority-may-2025-lookup-in-en): probable combined-authority source for that mapping.
- [April 2023 LAD to January 2021 LAU1/ITL lookup](https://www.data.gov.uk/dataset/e3a0a920-d0e0-49c0-b030-9db882eca78f/local-authority-district-april-2023-to-lau1-to-itl3-to-itl2-to-itl1-january-2021-lookup-in-the-): possible historical source for the older dictionary.

For covered ONS material: **Source: Office for National Statistics. Contains public sector information licensed under the Open Government Licence v3.0.** Apply the [ONS terms](https://www.ons.gov.uk/help/terms-conditions) and each dataset's individual terms and exceptions; the catalogue entries do not specify a dataset licence. These references do not establish the exact downloaded editions or project transformations. Update the source identifications if William confirms different products.

## Separately supplied material

| Material | Availability and limits |
|---|---|
| Orbis IP patents | Commercially licensed source. Users need authorised access, export/derived-data permissions and assessed LAD-year allocations. Original applicant-link records and complete mapping/weighting code are unavailable here. |
| GtR grants | GtR offers public access, but the project's allocated table is excluded. Its original extract/query/allocation workflow and redistribution clearance are unavailable. Commercial restriction is not inferred. |
| Accepted reference fit | `smc-2023-v1` is held externally and may contain restricted derived distributions. The public repository supplies its manifest fingerprint, not the payload. |
| Accepted inputs and outputs | Exact historical reproduction requires authorised external copies. The included official-source reconstruction may differ in vintages, geographical preparation and precision. |

These exclusions do not prevent synthetic execution or independent construction once users supply complete, authorised inputs. Neither schema validation nor a release scan grants reuse rights.

The [hybrid demonstration](reproduction.md#hybrid-demonstration) supplies entirely fabricated patent and grant counts under `examples/`, separate from the eleven-table bundle. It includes no Orbis or GtR observations and grants no rights to those excluded sources. Its composite scores, PCA weights and rankings are demonstration artefacts, not empirical Index results; the public-source tables retain their existing terms.

## Release scope

This release candidate is intended for a private repository. Public release awaits final ownership, software licensing and data redistribution confirmations. The documented source terms do not establish institutional approval or additional third-party permissions, and do not extend to the excluded inputs, controlled fitted distributions or future source downloads. Retain the source acknowledgements and applicable licence notices when reusing or distributing the material.

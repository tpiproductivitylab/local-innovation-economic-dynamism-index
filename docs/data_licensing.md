# Data licensing, attribution and availability

## Software and contributors

The code is owned by **The University of Manchester**. **TPI Data Lab** remains the research team responsible for the project. MIT remains the proposed licence for the software and fabricated synthetic examples, subject to the required institutional approval; [LICENSE](../LICENSE) records proposed terms and does not grant an operative software licence. The corrected copyright notice and proposed licence text require institutional review before public release. [Authors](../AUTHORS.md) records developers Alfonso Silva-Ruiz and Ming-Wei Hsu, current maintainer Ming-Wei Hsu and the institutional affiliation. Source data retain their separate terms below.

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

William has confirmed the following ONS Open Geography Portal products as the original sources for the supplied 2025 membership mapping:

- [Local Authority District (April 2025) to LAU1 to ITL3 to ITL2 to ITL1 (January 2025) Lookup in the UK](https://geoportal.statistics.gov.uk/datasets/6b9e75300d464335a4164b3da52f5ba1/explore): the ITL source.
- [Local Authority District to Combined Authority (May 2025) Lookup in EN](https://geoportal.statistics.gov.uk/datasets/ba77701e67bd4f3e80a97fb9a5fd4885/explore): the combined-authority source.

The [April 2023 LAD to January 2021 LAU1/ITL lookup](https://www.data.gov.uk/dataset/e3a0a920-d0e0-49c0-b030-9db882eca78f/local-authority-district-april-2023-to-lau1-to-itl3-to-itl2-to-itl1-january-2021-lookup-in-the-) remains a possible historical source for the separate older dictionary. Its origin is not established by confirmation of the two 2025 products. Exact original download snapshots and preparation steps remain undocumented.

For covered ONS lookup material: **Source: Office for National Statistics licensed under the Open Government Licence v.3.0.** Both Geoportal records refer to the [ONS geography licensing guidance](https://www.ons.gov.uk/methodology/geography/licences). Retain applicable dataset terms and exceptions. Source identification does not itself confirm institutional approval for public redistribution of the project-prepared files.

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

This release candidate is intended for a private repository. Code ownership is confirmed as The University of Manchester; public release still awaits the required software licensing and data redistribution confirmations. The documented source terms do not establish institutional approval or additional third-party permissions, and do not extend to the excluded inputs, controlled fitted distributions or future source downloads. Retain the source acknowledgements and applicable licence notices when reusing or distributing the material.

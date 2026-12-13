# Data reconstruction

From the repository root, install the dependencies and run:

```sh
python -m reconstruction --input-dir data/raw --output-dir outputs/reconstruction
```

The input tables must preserve the source application identifiers as text, including leading zeros. The construction uses eligible document issues through 31 December 2025. Prepare the same input snapshot and historical classifications to reproduce the reported results. The code archive contains no source or prepared patent data.

## PatentsView inputs

Place one `NAME.tsv` or `NAME.tsv.zip` per row in the input directory. Each ZIP should contain a single member named `NAME.tsv`; extra columns in the TSV are allowed.

| NAME | Required columns |
| --- | --- |
| `g_patent` | `patent_id`, `patent_type`, `patent_date`, `wipo_kind`, `withdrawn`, `filename` |
| `g_application` | `patent_id`, `application_id`, `filing_date` |
| `pg_published_application` | `pgpub_id`, `application_id`, `filing_date`, `published_date`, `wipo_kind`, `patent_type`, `filing_type`, `filename` |
| `g_pct_data` | `patent_id`, `pct_371_date`, `pct_doc_type`, `published_or_filed_date` |
| `pg_pct_data` | `pgpub_id`, `pct_371_date`, `pct_doc_type`, `published_or_filed_date` |
| `pg_granted_pgpubs_crosswalk` | `pgpub_id`, `patent_id`, `application_id` |
| `pg_ipc_at_issue` | `pgpub_id`, `ipc_sequence`, `section`, `ipc_class`, `ipc_version_indicator` |
| `g_ipc_at_issue` | `patent_id`, `ipc_sequence`, `section`, `ipc_class`, `ipc_version_indicator` |

## Additional input records

| Filename | Required columns and meaning |
| --- | --- |
| `grant_authority.parquet` | `doc`, `issued`, `flag`. ST.37 grant identifier with the `US` prefix, issue date, and withdrawal flag (`W` or null). |
| `pregrant_authority.parquet` | `doc`, `issued`, `flag`. ST.37 publication identifier with the `US` prefix, issue date, and withdrawal flag (`W` or null). To construct the IPC supplement from weekly publications, include `kind` and the historical weeks listed below. |
| `historical_filing_witness.csv` | `channel`, `doc`, `app`, `issued`, `original_filed`. Filing dates obtained from original front pages when the structured filing date is missing. Use `P` for publication and `G` for grant. Document identifiers use the PatentsView format and dates use ISO format. |
| `ipc_class_registry.csv` | `class3`, `status`. Use three-character IPC classes and `stable_on_observed_scope` to identify the classes retained in the stable-class diagnostics. |
| `historical_ipc_full_patch.parquet` | `pgpub_id`, `kind`, `issue_date` (YYYYMMDD), `ipc_sequence`, `ipc3`, `application_id`. Issue-time classifications missing from PatentsView. |

The original front-page filing dates and class registry are study-specific records. Supplying the public PatentsView tables alone does not reproduce the reconstruction.

You can supply `weekly_publications/` in place of `historical_ipc_full_patch.parquet`. Include the 52 Thursday issues in 2005 and the issues dated 17 February 2011, 3 August 2017 and 17 August 2017. The reader accepts `ipabYYYYMMDD.xml` or a ZIP named `ipabYYYYMMDD_wkNN.zip` containing that XML member. The historical ST.37 publication records must cover these weeks. The IPC supplement uses complete classifications on eligible A1 publications that agree with the PatentsView document and application identifiers and lack PatentsView issue-time classification.

## Outputs

| Output | Contents |
| --- | --- |
| `historical_panel.parquet` | Historical field counts by quarter for the 14 filing cohorts, through Q28. |
| `historical_states.parquet`, `label_events.parquet` | Application histories and eligible-document dates and classifications. |
| `applications.parquet` | Reconciled filing dates and first visibility for distinct application identifiers. |
| `formal_applications.parquet` | Application membership and publication and grant ages at H5, H7, H8 and H10. |
| `cohort_channels.parquet`, `maturity_channel_flow.csv`, `maturity_counts.parquet`, `maturity_lifecycle.parquet` | Cohort coverage by horizon and route of visibility. |
| `diagnostic_panel.parquet` | H7 channel-specific and matched-population field counts by quarter. |

Temporary work files are created under the selected output directory. Set `--threads` and `--memory-limit` to suit the available resources.

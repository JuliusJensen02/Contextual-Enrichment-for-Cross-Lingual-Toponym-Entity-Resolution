# Datasets

Three test sets of historical toponyms, each two or three gazetteers plus the golden links between them:

| Test set | Datasets | Folder |
|---|---|---|
| MEHDIE | Kima, Yaqut, al-Thurayya | `MEHDIE/` |
| Pleiades-Trismegistos | Pleiades, Trismegistos | `Pleades_Trismegistos/` |
| Wikidata zh-ru | Wikidata Chinese, Wikidata Russian | `Wikidata-zh-ru/` |

The datasets are loaded with `data_loader` (`TestSetLoader().load(TestSetName.MEHDIE)`); `data_loader/names.py`
lists every dataset and test set with its files.

## Folders, in processing order

| Folder | Contents | Written by |
|---|---|---|
| `00_original_datasets/` | the datasets as obtained, kept for transparency (see the READMEs there) | - |
| `01_cleaned_datasets/` | MEHDIE flattened to one row per place; Pleiades and Trismegistos with the matching features | earlier scripts, no longer in the repository (see git history) |
| `02_minimized_datasets/` | one TSV per dataset with only the attributes used for matching, under the same column names | `dataset_preparation/minimize_datasets.py` |
| `em/` | the golden links (ground truth) of each test set | given |
| `03_candidate_generation/` | the candidates of every pair of datasets: `{"candidates": {source id: [target ids, best first]}}` | `candidate_generation/export_candidates.py` |
| `04_train_validation_test/` | the labelled candidates split 60/20/20 per test set: `source_dataset, source_id, target_dataset, target_id, label` | `dataset_preparation/create_train_validation_test_sets.py` |

The golden links: `em/MEHDIE/em_internal.csv` (only the rows with `link_type` `same_as` are links),
`em/Pleades_Trismegistos/em.tsv` (`pleiades_id`, `trismegistos_id`) and `em/Wikidata-zh-ru/em.tsv` (`id_1`, `id_2`).

al-Thurayya is left out of the train/validation/test splits (MEHDIE is Kima-Yaqut there): only 19 of the 114
MEHDIE golden links involve it.

## Minimized datasets

`id` is the record id the golden links refer to; it is used for linking and scoring only. Every other column is
an attribute. Where several source columns are combined into one cell, the values are joined with ` | `.

| Column | Pleiades | Trismegistos | Kima, Yaqut, al-Thurayya | Wikidata |
|---|---|---|---|---|
| `title` | `title` | `title` (the Greek name) | `title` | `title` |
| `title_ipa` | `title_ipa` | `names_greek_ipa`, else `names_latin_ipa` | `title_ipa` | `title_ipa` |
| `name_variants` | `names_by_language`, `names_romanized`, `names_greek`, `names_latin` | `name_standard`, `names_greek`, `names_latin`, `names_egyptian`, `names_coptic`, `modern_name` | `name_variants` | `variants`, `replaces`, `replaced_by` |
| `lat`, `lon` | `lat`, `lon` | `lat`, `lon` | `lat`, `lon` | `lat`, `lon` |
| `country` | (empty) | `country`, `region`, `nomos_code`, `provincia` | `ccodes`, `relation` | `country`, `admin_unit`, `part_of` |
| `begin_date`, `end_date` | `year_from`, `year_to` | `begin_date`, `end_date` | `begin_date`, `end_date` | - |
| `types` | `place_types` | `status` | `types` | - |
| other | `details`, `description` | `text_snippets` | `description` | `wiki_title`, `capital`, `neighbours`, `population`, `inception`, `dissolved`, `instance_of_label`, `described_by`, `description` |

## Attribute categories

Entity matching varies which attribute categories the methods see (`DATASET_CATEGORIES` in
`entity_matching/data_preparation.py`); the title (names) is always included. Share of records with a value in
each category:

| Dataset | Records | name_variants | absolute_geography | relational_geography | temporal | classification | description |
|---|---:|---:|---:|---:|---:|---:|---:|
| Kima | 14,341 | 100 % | 60 % | 97 % | 100 % | 4 % | 12 % |
| Yaqut | 15,904 | 100 % | 17 % | 28 % | 100 % | 90 % | 17 % |
| al-Thurayya | 4,482 | 100 % | 100 % | 100 % | 100 % | 0 % | 100 % |
| Pleiades | 3,915 | 100 % | 79 % | 0 % | 98 % | 100 % | 100 % |
| Trismegistos | 535 | 100 % | 49 % | 100 % | 99 % | 99 % | 70 % |
| Wikidata zh | 14,562 | 100 % | 93 % | 93 % | 28 % | 100 % | 42 % |
| Wikidata ru | 6,425 | 100 % | 100 % | 99 % | 48 % | 100 % | 52 % |

The MEHDIE dates are not place-specific: every Yaqut record has 632-1250, every al-Thurayya record 800-1000, and
Kima records have 2000-2000 or 1800-1800.

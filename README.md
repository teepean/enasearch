# ENA Search Assistant

A Python-based search tool for the European Nucleotide Archive (ENA) Portal API with database tracking for new results.

## Features

- Search across all ENA result types (samples, studies, assemblies, etc.)
- Support for complex queries or simple term-based searches
- Sort results by any field (e.g., publication date)
- SQLite database to track seen records
- Filter to show only new results not in database
- Export results in TSV or JSON format

## Quick Start

### Basic Search

```bash
# Search for "ancient" in study descriptions
python3 ena_search.py -r study -q "description=\"*ancient*\"" -l 10

# Search for human samples
python3 ena_search.py -r sample -q "tax_eq(9606)" -l 10
```

### Search with Terms File

Create a file with search terms (one per line):

```bash
cat > search_terms.txt << 'EOF'
ancient
medieval
adna
neolithic
paleolithic
EOF
```

Then search using the terms file:

```bash
# Get count
python3 ena_search.py -r study -t search_terms.txt --count

# Get latest results
python3 ena_search.py -r study -t search_terms.txt \
  -f "study_accession,study_title,first_public" \
  -s first_public --reverse -l 0
```

### Database Tracking

Track which records you've already seen:

```bash
# First run: add all results to database
python3 ena_search.py -r study -t search_terms.txt -l 0 --add-to-db

# Later: show only new results
python3 ena_search.py -r study -t search_terms.txt --new-only --add-to-db -l 0

# Check database statistics
python3 ena_search.py --db-stats
```

## Command-Line Options

### Core Options

- `-r, --result` - Result type (study, sample, assembly, etc.)
- `-q, --query` - Search query string
- `-t, --terms-file` - File with search terms (one per line)
- `-f, --fields` - Comma-separated list of fields to return
- `-l, --limit` - Maximum results (default: 100, use 0 for all)

### Sorting

- `-s, --sort` - Field to sort by (e.g., first_public, last_updated)
- `--reverse` - Sort descending (newest first)

### Database

- `--db` - Database file path (default: ena_records.db)
- `--new-only` - Show only results not in database
- `--add-to-db` - Add results to database
- `--db-stats` - Show database statistics

### Other

- `-o, --format` - Output format: tsv or json (default: tsv)
- `-p, --portal` - Data portal: ena, pathogen, faang, metagenome
- `--count` - Get count of results instead of full data
- `--list-fields` - List available fields (returnable or searchable)

## Common Use Cases

### Monitor for new ancient DNA studies

```bash
# Initial setup
python3 ena_search.py -r study -t search_terms.txt -l 0 --add-to-db

# Daily check for new studies (sorted by latest first)
python3 ena_search.py -r study -t search_terms.txt \
  --new-only --add-to-db \
  -s first_public --reverse \
  -f "study_accession,study_title,first_public" \
  -l 0 > new_studies.txt
```

### Export all ancient DNA samples

```bash
python3 ena_search.py -r sample \
  -q "description=\"*ancient dna*\" OR description=\"*adna*\"" \
  -f "sample_accession,scientific_name,collection_date,description" \
  -l 0 > ancient_samples.tsv
```

### Search with date filtering

```bash
# Samples collected after 2020
python3 ena_search.py -r sample \
  -q "tax_eq(9606) AND collection_date>=2020-01-01" \
  -f "sample_accession,scientific_name,collection_date"
```

## Files

- `ena_search.py` - Main script
- `search_terms.txt` - Example terms file
- `ena_records.db` - SQLite database (created automatically)
- `ENA-Portal-API-doc.docx` - API documentation

## Tips

1. **Start small**: Use `-l 10` when testing queries
2. **Check counts first**: Use `--count` to see how many results match
3. **List fields**: Use `--list-fields returnable` to see available fields
4. **Latest first**: Combine `-s first_public --reverse` for newest results
5. **Comments in terms file**: Lines starting with `#` are ignored

## Examples

See `python3 ena_search.py --help` for more examples.

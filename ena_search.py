#!/usr/bin/env python3
"""
ENA (European Nucleotide Archive) Search Assistant
Search ENA Portal API for various data types including samples, studies, reads, assemblies, etc.
"""

import argparse
import requests
import sys
import json
import sqlite3
from typing import Optional, Set
from io import StringIO
from datetime import datetime
import csv


class ENADatabase:
    """Database for tracking seen ENA records"""

    def __init__(self, db_path: str = 'ena_records.db'):
        """Initialize database connection"""
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self._create_tables()

    def _create_tables(self):
        """Create database tables if they don't exist"""
        cursor = self.conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS seen_records (
                accession TEXT PRIMARY KEY,
                result_type TEXT NOT NULL,
                first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                metadata TEXT
            )
        ''')
        self.conn.commit()

    def add_accessions(self, accessions: list, result_type: str, metadata: dict = None):
        """Add accessions to the database"""
        cursor = self.conn.cursor()
        metadata_json = json.dumps(metadata) if metadata else None
        for accession in accessions:
            cursor.execute('''
                INSERT OR IGNORE INTO seen_records (accession, result_type, metadata)
                VALUES (?, ?, ?)
            ''', (accession, result_type, metadata_json))
        self.conn.commit()

    def get_seen_accessions(self, result_type: Optional[str] = None) -> Set[str]:
        """Get all seen accessions, optionally filtered by result type"""
        cursor = self.conn.cursor()
        if result_type:
            cursor.execute('SELECT accession FROM seen_records WHERE result_type = ?', (result_type,))
        else:
            cursor.execute('SELECT accession FROM seen_records')
        return {row[0] for row in cursor.fetchall()}

    def get_stats(self) -> dict:
        """Get database statistics"""
        cursor = self.conn.cursor()
        cursor.execute('SELECT result_type, COUNT(*) FROM seen_records GROUP BY result_type')
        stats = dict(cursor.fetchall())
        cursor.execute('SELECT COUNT(*) FROM seen_records')
        stats['total'] = cursor.fetchone()[0]
        return stats

    def close(self):
        """Close database connection"""
        self.conn.close()


class ENASearch:
    """Search assistant for ENA Portal API"""

    BASE_URL = "https://www.ebi.ac.uk/ena/portal/api"

    RESULT_TYPES = [
        'read_run', 'read_experiment', 'read_study',
        'analysis', 'analysis_study',
        'sample', 'study', 'assembly',
        'sequence', 'wgs_set', 'tsa_set', 'tls_set',
        'coding', 'noncoding', 'taxon'
    ]

    def __init__(self, result_type: str = 'sample', format: str = 'tsv',
                 data_portal: str = 'ena', limit: int = 100):
        """
        Initialize ENA Search

        Args:
            result_type: Type of result to search (default: sample)
            format: Output format - 'tsv' or 'json' (default: tsv)
            data_portal: Data portal to search - 'ena', 'pathogen', 'faang', 'metagenome' (default: ena)
            limit: Maximum number of results to return (default: 100, set to 0 for all)
        """
        if result_type not in self.RESULT_TYPES:
            raise ValueError(f"Invalid result_type. Choose from: {', '.join(self.RESULT_TYPES)}")

        self.result_type = result_type
        self.format = format
        self.data_portal = data_portal
        self.limit = limit

    def search(self, query: str, fields: Optional[str] = None,
               username: Optional[str] = None, password: Optional[str] = None,
               sort_by: Optional[str] = None, reverse: bool = False) -> str:
        """
        Perform a search against ENA Portal API

        Args:
            query: Search query string (e.g., 'tax_eq(9606) AND collection_date>=2020')
            fields: Comma-separated list of fields to return (default: accession and description)
            username: Username for authenticated searches (optional)
            password: Password for authenticated searches (optional)
            sort_by: Field name to sort results by (optional, applied locally after fetch)
            reverse: Reverse sort order (default: False = ascending, True = descending)

        Returns:
            Search results as string (TSV or JSON format)
        """
        endpoint = f"{self.BASE_URL}/search"

        params = {
            'result': self.result_type,
            'query': query,
            'format': self.format,
            'dataPortal': self.data_portal,
            'limit': self.limit
        }

        if fields:
            params['fields'] = fields

        auth = None
        if username and password:
            auth = (username, password)

        try:
            response = requests.get(endpoint, params=params, auth=auth)
            response.raise_for_status()
            result = response.text

            # Apply local sorting if requested
            if sort_by and result.strip():
                result = self._sort_results(result, sort_by, reverse)

            return result
        except requests.exceptions.RequestException as e:
            return f"Error: {e}"

    def _sort_results(self, data: str, sort_by: str, reverse: bool = False) -> str:
        """
        Sort results locally by a specified field

        Args:
            data: TSV or JSON data from API
            sort_by: Field name to sort by
            reverse: Reverse sort order

        Returns:
            Sorted data in original format
        """
        if self.format == 'json':
            return self._sort_json(data, sort_by, reverse)
        else:
            return self._sort_tsv(data, sort_by, reverse)

    def _sort_tsv(self, data: str, sort_by: str, reverse: bool = False) -> str:
        """Sort TSV data by field"""
        lines = data.strip().split('\n')
        if len(lines) <= 1:
            return data

        # Parse header
        header = lines[0].split('\t')
        if sort_by not in header:
            print(f"Warning: Field '{sort_by}' not found in results. Available fields: {', '.join(header)}",
                  file=sys.stderr)
            return data

        sort_index = header.index(sort_by)

        # Parse and sort data rows
        data_rows = [line.split('\t') for line in lines[1:]]

        # Sort with proper handling of dates, numbers, and text
        def sort_key(row):
            if sort_index >= len(row):
                return ''
            value = row[sort_index]
            # Try to parse as number first
            try:
                return float(value)
            except ValueError:
                return value

        data_rows.sort(key=sort_key, reverse=reverse)

        # Reconstruct TSV
        sorted_lines = [lines[0]] + ['\t'.join(row) for row in data_rows]
        return '\n'.join(sorted_lines)

    def _sort_json(self, data: str, sort_by: str, reverse: bool = False) -> str:
        """Sort JSON data by field"""
        try:
            records = json.loads(data)
            if not isinstance(records, list) or not records:
                return data

            if sort_by not in records[0]:
                available = ', '.join(records[0].keys())
                print(f"Warning: Field '{sort_by}' not found in results. Available fields: {available}",
                      file=sys.stderr)
                return data

            # Sort with proper handling of dates, numbers, and text
            def sort_key(record):
                value = record.get(sort_by, '')
                # Try to parse as number first
                try:
                    return float(value)
                except (ValueError, TypeError):
                    return value

            records.sort(key=sort_key, reverse=reverse)
            return json.dumps(records, indent=2)
        except json.JSONDecodeError:
            return data

    def filter_new_results(self, data: str, seen_accessions: Set[str]) -> tuple[str, list]:
        """
        Filter results to show only new (unseen) accessions

        Args:
            data: TSV or JSON data from API
            seen_accessions: Set of accessions already seen

        Returns:
            Tuple of (filtered_data, new_accessions_list)
        """
        if self.format == 'json':
            return self._filter_json(data, seen_accessions)
        else:
            return self._filter_tsv(data, seen_accessions)

    def _filter_tsv(self, data: str, seen_accessions: Set[str]) -> tuple[str, list]:
        """Filter TSV data to show only new accessions"""
        lines = data.strip().split('\n')
        if len(lines) <= 1:
            return data, []

        # Parse header and find accession column
        header = lines[0].split('\t')

        # Find accession column (usually first column or contains 'accession')
        accession_col = 0
        for i, col in enumerate(header):
            if 'accession' in col.lower():
                accession_col = i
                break

        # Filter rows
        new_rows = []
        new_accessions = []
        for line in lines[1:]:
            cols = line.split('\t')
            if accession_col < len(cols):
                accession = cols[accession_col]
                if accession not in seen_accessions:
                    new_rows.append(line)
                    new_accessions.append(accession)

        # Reconstruct TSV
        if new_rows:
            filtered_data = '\n'.join([lines[0]] + new_rows)
        else:
            filtered_data = lines[0]  # Just header

        return filtered_data, new_accessions

    def _filter_json(self, data: str, seen_accessions: Set[str]) -> tuple[str, list]:
        """Filter JSON data to show only new accessions"""
        try:
            records = json.loads(data)
            if not isinstance(records, list) or not records:
                return data, []

            # Find accession field
            accession_field = None
            for key in records[0].keys():
                if 'accession' in key.lower():
                    accession_field = key
                    break

            if not accession_field:
                return data, []

            # Filter records
            new_records = []
            new_accessions = []
            for record in records:
                accession = record.get(accession_field)
                if accession and accession not in seen_accessions:
                    new_records.append(record)
                    new_accessions.append(accession)

            return json.dumps(new_records, indent=2), new_accessions
        except json.JSONDecodeError:
            return data, []

    def get_available_fields(self, field_type: str = 'returnable') -> str:
        """
        Get available fields for the current result type

        Args:
            field_type: Type of fields - 'returnable' or 'searchable'

        Returns:
            List of available fields
        """
        endpoint_map = {
            'returnable': f"{self.BASE_URL}/returnFields",
            'searchable': f"{self.BASE_URL}/searchFields"
        }

        endpoint = endpoint_map.get(field_type)
        if not endpoint:
            return f"Invalid field_type. Choose 'returnable' or 'searchable'"

        params = {'result': self.result_type}

        try:
            response = requests.get(endpoint, params=params)
            response.raise_for_status()
            return response.text
        except requests.exceptions.RequestException as e:
            return f"Error: {e}"

    def count(self, query: str, username: Optional[str] = None,
              password: Optional[str] = None) -> str:
        """
        Get count of results matching the query

        Args:
            query: Search query string
            username: Username for authenticated searches (optional)
            password: Password for authenticated searches (optional)

        Returns:
            Count of matching results
        """
        endpoint = f"{self.BASE_URL}/count"

        params = {
            'result': self.result_type,
            'query': query,
            'dataPortal': self.data_portal
        }

        auth = None
        if username and password:
            auth = (username, password)

        try:
            response = requests.get(endpoint, params=params, auth=auth)
            response.raise_for_status()
            return response.text
        except requests.exceptions.RequestException as e:
            return f"Error: {e}"


def write_output(content: str, output_file: Optional[str] = None):
    """
    Write content to file or stdout

    Args:
        content: Content to write
        output_file: Output file path (if None, writes to stdout)
    """
    if output_file:
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(content)
            print(f"# Results written to: {output_file}", file=sys.stderr)
        except IOError as e:
            print(f"Error writing to file {output_file}: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        print(content)


def main():
    """Command-line interface for ENA Search"""
    parser = argparse.ArgumentParser(
        description='ENA Portal Search Assistant - Search European Nucleotide Archive',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Search for "ancient" in sample descriptions
  %(prog)s -r sample -q "description=\"*ancient*\"" -l 10

  # Search for studies sorted by latest first (most recent publication date)
  %(prog)s -r study -q "description=\"*ancient*\"" -f "study_accession,study_title,first_public" -s first_public --reverse -l 10

  # Search for human samples collected after 2020 and save to file
  %(prog)s -r sample -q "tax_eq(9606) AND collection_date>=2020-01-01" -f "sample_accession,scientific_name,collection_date" -O results.tsv

  # Search for studies containing "COVID"
  %(prog)s -r study -q "study_title=\"*COVID*\"" -l 20

  # Get count of matching results
  %(prog)s -r sample -q "tax_eq(9606)" --count

  # List available returnable fields
  %(prog)s -r sample --list-fields returnable

  # Search using terms from a file
  %(prog)s -r study -t search_terms.txt -f "study_accession,study_title,first_public" -s first_public --reverse -l 0

  # Add search results to database
  %(prog)s -r study -t search_terms.txt -l 0 --add-to-db

  # Show only new results not in database
  %(prog)s -r study -t search_terms.txt --new-only -l 0

  # Show only new results and add them to database, save to file
  %(prog)s -r study -t search_terms.txt --new-only --add-to-db -s first_public --reverse -l 0 -O new_studies.tsv

  # Show database statistics
  %(prog)s --db-stats
        """
    )

    parser.add_argument('-r', '--result', dest='result_type',
                       default='sample', choices=ENASearch.RESULT_TYPES,
                       help='Result type to search (default: sample)')

    parser.add_argument('-q', '--query', type=str,
                       help='Search query (e.g., "description=*ancient*")')

    parser.add_argument('-t', '--terms-file', type=str,
                       help='File with search terms (one per line). Creates OR query across description and study_title fields')

    parser.add_argument('-f', '--fields', type=str,
                       help='Comma-separated list of fields to return')

    parser.add_argument('-o', '--format', choices=['tsv', 'json'],
                       default='tsv', help='Output format (default: tsv)')

    parser.add_argument('-p', '--portal', dest='data_portal',
                       choices=['ena', 'pathogen', 'faang', 'metagenome'],
                       default='ena', help='Data portal to search (default: ena)')

    parser.add_argument('-l', '--limit', type=int, default=100,
                       help='Maximum number of results (default: 100, use 0 for all)')

    parser.add_argument('-u', '--username', type=str,
                       help='Username for authenticated searches')

    parser.add_argument('-w', '--password', type=str,
                       help='Password for authenticated searches')

    parser.add_argument('--count', action='store_true',
                       help='Get count of matching results instead of full results')

    parser.add_argument('--list-fields', choices=['returnable', 'searchable'],
                       help='List available fields for the result type')

    parser.add_argument('-s', '--sort', type=str, dest='sort_by',
                       help='Field name to sort results by (e.g., first_public, last_updated)')

    parser.add_argument('--reverse', action='store_true',
                       help='Reverse sort order (descending instead of ascending)')

    parser.add_argument('--db', type=str, default='ena_records.db',
                       help='Path to SQLite database for tracking seen records (default: ena_records.db)')

    parser.add_argument('--new-only', action='store_true',
                       help='Show only new results not in database')

    parser.add_argument('--add-to-db', action='store_true',
                       help='Add results to database after searching')

    parser.add_argument('--db-stats', action='store_true',
                       help='Show database statistics and exit')

    parser.add_argument('-O', '--output', type=str,
                       help='Output file path (if not specified, prints to stdout)')

    args = parser.parse_args()

    # Create ENA search instance
    ena = ENASearch(
        result_type=args.result_type,
        format=args.format,
        data_portal=args.data_portal,
        limit=args.limit
    )

    # Initialize database if needed
    db = None
    if args.db_stats or args.new_only or args.add_to_db:
        db = ENADatabase(args.db)

    # Show database stats if requested
    if args.db_stats:
        stats = db.get_stats()
        output = "Database Statistics:\n"
        output += f"Total records: {stats.get('total', 0)}\n"
        output += "\nBy result type:\n"
        for result_type, count in sorted(stats.items()):
            if result_type != 'total':
                output += f"  {result_type}: {count}\n"
        write_output(output.rstrip(), args.output)
        db.close()
        return

    # List fields if requested
    if args.list_fields:
        result = ena.get_available_fields(args.list_fields)
        write_output(result, args.output)
        if db:
            db.close()
        return

    # Build query from terms file or use provided query
    query = args.query
    if args.terms_file:
        try:
            with open(args.terms_file, 'r') as f:
                terms = [line.strip() for line in f if line.strip() and not line.strip().startswith('#')]

            if not terms:
                parser.error(f"No valid terms found in {args.terms_file}")

            # Build OR query across description and study_title for each term
            term_queries = []
            for term in terms:
                term_queries.append(f'(description="*{term}*" OR study_title="*{term}*")')

            query = ' OR '.join(term_queries)

        except FileNotFoundError:
            parser.error(f"Terms file not found: {args.terms_file}")
        except Exception as e:
            parser.error(f"Error reading terms file: {e}")

    # Require query for search/count operations
    if not query:
        parser.error("Either query (-q/--query) or terms file (-t/--terms-file) is required")

    # Perform count or search
    if args.count:
        result = ena.count(query, args.username, args.password)
        write_output(result, args.output)
    else:
        result = ena.search(query, args.fields, args.username, args.password,
                           args.sort_by, args.reverse)

        # Filter for new results if requested
        new_accessions = []
        if args.new_only and db:
            seen = db.get_seen_accessions(args.result_type)
            result, new_accessions = ena.filter_new_results(result, seen)
            print(f"# Found {len(new_accessions)} new records not in database", file=sys.stderr)

        write_output(result, args.output)

        # Add to database if requested
        if args.add_to_db and db:
            if args.new_only and new_accessions:
                # Only add the new ones we just found
                db.add_accessions(new_accessions, args.result_type)
                print(f"# Added {len(new_accessions)} new accessions to database", file=sys.stderr)
            elif not args.new_only:
                # Extract all accessions from results and add them
                _, all_accessions = ena.filter_new_results(result, set())
                db.add_accessions(all_accessions, args.result_type)
                print(f"# Added {len(all_accessions)} accessions to database", file=sys.stderr)

    # Close database connection
    if db:
        db.close()


if __name__ == '__main__':
    main()
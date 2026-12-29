#include <sqlite3.h>
#include <stdio.h>
static int cb(void *q, int n, char **v, char **c) { printf("%s = %s\n", (char*)q, v[0] ? v[0] : "NULL"); return 0; }
int main(int argc, char **argv) {
  const char *Q[] = {"SELECT sqlite_version()", "SELECT sqlite_source_id()",
  "PRAGMA page_size", "PRAGMA auto_vacuum", "PRAGMA journal_mode", "PRAGMA cache_size", "PRAGMA synchronous",
  "PRAGMA foreign_keys", "PRAGMA temp_store", "PRAGMA recursive_triggers", "PRAGMA mmap_size", "PRAGMA secure_delete",
  "PRAGMA cell_size_check", "PRAGMA trusted_schema", "PRAGMA automatic_index", "PRAGMA case_sensitive_like",
  "PRAGMA legacy_alter_table", "PRAGMA encoding", "PRAGMA locking_mode", "PRAGMA wal_autocheckpoint", "PRAGMA journal_size_limit",
  "PRAGMA max_page_count", "PRAGMA analysis_limit", "PRAGMA hard_heap_limit", "PRAGMA soft_heap_limit", "PRAGMA threads",
  "PRAGMA reverse_unordered_selects", "PRAGMA defer_foreign_keys", "PRAGMA query_only", "PRAGMA writable_schema",
  "PRAGMA compile_options", "PRAGMA fullfsync", "PRAGMA checkpoint_fullfsync", "PRAGMA journal_mode = WAL", "PRAGMA synchronous", "PRAGMA journal_size_limit", "PRAGMA secure_delete", "PRAGMA legacy_alter_table", "PRAGMA cache_size", 0};
  sqlite3 *db; sqlite3_open_v2(argv[1], &db, SQLITE_OPEN_READWRITE|SQLITE_OPEN_CREATE, 0);
  for (int i = 0; Q[i]; i++) { char *e = 0; if (sqlite3_exec(db, Q[i], cb, (void*)Q[i], &e) != SQLITE_OK) printf("%s ! %s\n", Q[i], e); }
  const char *N[] = {"LENGTH","SQL_LENGTH","COLUMN","EXPR_DEPTH","COMPOUND_SELECT","VDBE_OP","FUNCTION_ARG","ATTACHED","LIKE_PATTERN_LENGTH","VARIABLE_NUMBER","TRIGGER_DEPTH","WORKER_THREADS"};
  for (int i = 0; i < 12; i++) printf("LIMIT_%s = %d\n", N[i], sqlite3_limit(db, i, -1));
  printf("threadsafe = %d\n", sqlite3_threadsafe());
  for (int i = 0; i < 12; i++) { int was = sqlite3_limit(db, i, 0x7fffffff); printf("LIMIT_%s max = %d\n", N[i], sqlite3_limit(db, i, -1)); sqlite3_limit(db, i, was);}
  return 0;
}

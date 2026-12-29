use libsql::ffi;
const QUERIES: &[&str] = &[
  "SELECT sqlite_version()", "SELECT sqlite_source_id()",
  "PRAGMA page_size", "PRAGMA auto_vacuum", "PRAGMA journal_mode", "PRAGMA cache_size", "PRAGMA synchronous",
  "PRAGMA foreign_keys", "PRAGMA temp_store", "PRAGMA recursive_triggers", "PRAGMA mmap_size", "PRAGMA secure_delete",
  "PRAGMA cell_size_check", "PRAGMA trusted_schema", "PRAGMA automatic_index", "PRAGMA case_sensitive_like",
  "PRAGMA legacy_alter_table", "PRAGMA encoding", "PRAGMA locking_mode", "PRAGMA wal_autocheckpoint", "PRAGMA journal_size_limit",
  "PRAGMA max_page_count", "PRAGMA analysis_limit", "PRAGMA hard_heap_limit", "PRAGMA soft_heap_limit", "PRAGMA threads",
  "PRAGMA reverse_unordered_selects", "PRAGMA defer_foreign_keys", "PRAGMA query_only", "PRAGMA writable_schema",
  "PRAGMA compile_options", "PRAGMA fullfsync", "PRAGMA checkpoint_fullfsync", "PRAGMA journal_mode = WAL", "PRAGMA synchronous", "PRAGMA journal_size_limit", "PRAGMA secure_delete", "PRAGMA legacy_alter_table", "PRAGMA cache_size",
];
#[tokio::main(flavor = "current_thread")]
async fn main() {
  let path = std::env::args().nth(1).unwrap();
  let db = libsql::Builder::new_local(&path).build().await.unwrap();
  let conn = db.connect().unwrap();
  for q in QUERIES {
    match conn.query(q, ()).await {
      Ok(mut rows) => { while let Some(r) = rows.next().await.unwrap() { println!("{q} = {:?}", r.get_value(0).unwrap()); } }
      Err(e) => println!("{q} ! {e}"),
    }
  }
  let names = ["LENGTH","SQL_LENGTH","COLUMN","EXPR_DEPTH","COMPOUND_SELECT","VDBE_OP","FUNCTION_ARG","ATTACHED","LIKE_PATTERN_LENGTH","VARIABLE_NUMBER","TRIGGER_DEPTH","WORKER_THREADS"];
  let c = std::ffi::CString::new(path).unwrap();
  let mut raw = std::ptr::null_mut();
  unsafe { ffi::sqlite3_open_v2(c.as_ptr(), &mut raw, ffi::SQLITE_OPEN_READWRITE | ffi::SQLITE_OPEN_CREATE, std::ptr::null()); }
  for (i, n) in names.iter().enumerate() {
    println!("LIMIT_{n} = {}", unsafe { ffi::sqlite3_limit(raw, i as i32, -1) });
  }
  println!("threadsafe = {}", unsafe { ffi::sqlite3_threadsafe() });
}

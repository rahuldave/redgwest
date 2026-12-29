//! Reference outputs of yaml_serde 0.10.7 for port/scripts/yaml_serde_fuzz.py.
//!
//! `docs`: stdin is a JSON array of YAML documents; prints a JSON array with, per document,
//! `[value, json, task, author, iteration]`: `from_str::<Value>` written back with `to_string`,
//! `from_str::<serde_json::Value>` with `serde_json::to_string`, and summaries of gest's
//! `TaskFile`, `AuthorFile` and `IterationFile` (ids as plain strings; `BADID` when an id would
//! make gest's `Id::from` panic: ids are read as `PId`, which panics at the same point of the
//! stream as gest's `#[serde(from = "String")] Id`). Errors print as `ERR <Display>`.
//!
//! `json`: stdin is a JSON array of JSON texts; prints `[to_string(&{"k": v}),
//! from_str::<serde_json::Value>(that) or ERR]` per value.
//!
//! `strs`: stdin is a JSON array of strings; prints `[to_string(&s), to_string(&{k: s}),
//! from_str::<{k: String}>(that) or ERR]` per string.
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use std::io::Read;

/// gest's `Id`: `#[serde(from = "String")]`, and `From<String>` panics on a malformed id.
#[derive(Deserialize)]
#[serde(from = "String")]
struct PId(String);

impl From<String> for PId {
  fn from(s: String) -> Self {
    if !ok_id(&s) { panic!("invalid Id"); }
    PId(s)
  }
}

#[derive(Deserialize)]
#[allow(dead_code)]
struct TaskFile {
  #[serde(default)] deleted_at: Option<DateTime<Utc>>,
  id: PId,
  title: String,
  status: String,
  #[serde(default)] priority: Option<u8>,
  #[serde(default)] assigned_to: Option<PId>,
  #[serde(default)] description: String,
  #[serde(default)] tags: Vec<String>,
  #[serde(default)] metadata: serde_json::Value,
  created_at: DateTime<Utc>,
  updated_at: DateTime<Utc>,
  #[serde(default)] resolved_at: Option<DateTime<Utc>>,
}

#[derive(Deserialize, Debug)]
#[serde(rename_all = "lowercase")]
enum Primitive { Agent, Human }

#[derive(Deserialize)]
#[allow(dead_code)]
struct AuthorFile {
  #[serde(default)] deleted_at: Option<DateTime<Utc>>,
  id: PId,
  name: String,
  #[serde(default)] email: Option<String>,
  author_type: Primitive,
  created_at: DateTime<Utc>,
  updated_at: DateTime<Utc>,
}

#[derive(Deserialize)]
#[allow(dead_code)]
struct IterationFile {
  #[serde(default)] deleted_at: Option<DateTime<Utc>>,
  id: PId,
  title: String,
  status: String,
  #[serde(default)] description: String,
  #[serde(default)] tags: Vec<String>,
  #[serde(default)] phases: Vec<PhaseGroup>,
  #[serde(default)] metadata: serde_json::Value,
  created_at: DateTime<Utc>,
  updated_at: DateTime<Utc>,
  #[serde(default)] completed_at: Option<DateTime<Utc>>,
}

#[derive(Deserialize)]
struct PhaseGroup { phase: u32, tasks: Vec<PId> }

#[derive(Serialize, Deserialize)]
struct K { k: String }

fn ok_id(s: &str) -> bool {
  s.len() == 32 && s.bytes().all(|c| (b'k'..=b'z').contains(&c))
}

/// `f()`, or `None` when it panics (a malformed id).
fn catch<T>(f: impl FnOnce() -> T) -> Option<T> {
  std::panic::catch_unwind(std::panic::AssertUnwindSafe(f)).ok()
}

fn dt(d: &Option<DateTime<Utc>>) -> serde_json::Value {
  match d { Some(d) => d.to_rfc3339().into(), None => serde_json::Value::Null }
}

fn task(d: &str) -> String {
  match catch(|| yaml_serde::from_str::<TaskFile>(d)) {
    None => "BADID".into(),
    Some(Err(e)) => format!("ERR {}", e),
    Some(Ok(t)) => {
      serde_json::json!({
        "deleted_at": dt(&t.deleted_at), "id": t.id.0, "title": t.title, "status": t.status,
        "priority": t.priority, "assigned_to": t.assigned_to.map(|a| a.0), "description": t.description,
        "tags": t.tags, "metadata": serde_json::to_string(&t.metadata).unwrap(),
        "created_at": t.created_at.to_rfc3339(), "updated_at": t.updated_at.to_rfc3339(),
        "resolved_at": dt(&t.resolved_at),
      }).to_string()
    }
  }
}

fn author(d: &str) -> String {
  match catch(|| yaml_serde::from_str::<AuthorFile>(d)) {
    None => "BADID".into(),
    Some(Err(e)) => format!("ERR {}", e),
    Some(Ok(a)) => {
      serde_json::json!({
        "deleted_at": dt(&a.deleted_at), "id": a.id.0, "name": a.name, "email": a.email,
        "author_type": format!("{:?}", a.author_type),
        "created_at": a.created_at.to_rfc3339(), "updated_at": a.updated_at.to_rfc3339(),
      }).to_string()
    }
  }
}

fn iteration(d: &str) -> String {
  match catch(|| yaml_serde::from_str::<IterationFile>(d)) {
    None => "BADID".into(),
    Some(Err(e)) => format!("ERR {}", e),
    Some(Ok(i)) => {
      let phases: Vec<serde_json::Value> = i.phases.iter().map(|p| serde_json::json!({"phase": p.phase, "tasks": p.tasks.iter().map(|t| t.0.clone()).collect::<Vec<_>>()})).collect();
      serde_json::json!({
        "deleted_at": dt(&i.deleted_at), "id": i.id.0, "title": i.title, "status": i.status,
        "description": i.description, "tags": i.tags, "phases": phases,
        "metadata": serde_json::to_string(&i.metadata).unwrap(),
        "created_at": i.created_at.to_rfc3339(), "updated_at": i.updated_at.to_rfc3339(),
        "completed_at": dt(&i.completed_at),
      }).to_string()
    }
  }
}

fn main() {
  std::panic::set_hook(Box::new(|_| {}));
  let mode = std::env::args().nth(1).unwrap();
  let mut input = String::new();
  std::io::stdin().read_to_string(&mut input).unwrap();
  let vals: Vec<String> = serde_json::from_str(&input).unwrap();
  let mut out: Vec<Vec<String>> = Vec::new();
  for d in vals {
    if mode == "docs" {
      let value = match yaml_serde::from_str::<yaml_serde::Value>(&d) {
        Ok(v) => match yaml_serde::to_string(&v) { Ok(s) => s, Err(e) => format!("ERR {}", e) },
        Err(e) => format!("ERR {}", e),
      };
      let json = match yaml_serde::from_str::<serde_json::Value>(&d) {
        Ok(v) => serde_json::to_string(&v).unwrap(),
        Err(e) => format!("ERR {}", e),
      };
      out.push(vec![value, json, task(&d), author(&d), iteration(&d)]);
    } else if mode == "json" {
      let v: serde_json::Value = serde_json::from_str(&d).unwrap();
      let mut m = serde_json::Map::new();
      m.insert("k".into(), v);
      let e = yaml_serde::to_string(&serde_json::Value::Object(m)).unwrap();
      let back = match yaml_serde::from_str::<serde_json::Value>(&e) { Ok(b) => serde_json::to_string(&b).unwrap(), Err(x) => format!("ERR {}", x) };
      out.push(vec![e, back]);
    } else {
      let e = yaml_serde::to_string(&d).unwrap();
      let m = yaml_serde::to_string(&K { k: d.clone() }).unwrap();
      let back = match yaml_serde::from_str::<K>(&m) { Ok(k) => k.k, Err(e) => format!("ERR {}", e) };
      out.push(vec![e, m, back]);
    }
  }
  print!("{}", serde_json::to_string(&out).unwrap());
}

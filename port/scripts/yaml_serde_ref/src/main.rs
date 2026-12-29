use std::io::Read;
use serde::Deserialize;
#[derive(Debug, Deserialize)]
#[allow(dead_code)]
struct IterationFile {
  #[serde(default)] deleted_at: Option<chrono::DateTime<chrono::Utc>>,
  id: String, title: String, status: String,
  #[serde(default)] description: String,
  #[serde(default)] tags: Vec<String>,
  #[serde(default)] phases: Vec<PhaseGroup>,
  #[serde(default)] metadata: serde_json::Value,
  created_at: chrono::DateTime<chrono::Utc>, updated_at: chrono::DateTime<chrono::Utc>,
  #[serde(default)] priority: Option<u8>,
  #[serde(default)] completed_at: Option<chrono::DateTime<chrono::Utc>>,
}
#[derive(Debug, Deserialize)]
#[allow(dead_code)]
struct PhaseGroup { phase: u32, tasks: Vec<String> }

// mode "emit": stdin = JSON array of serde_json values; prints for each: yaml of {"k": value} then "\x00\n"
// mode "value": stdin = YAML text; prints yaml_serde::from_str::<Value> re-serialized or error
fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).unwrap();
    if mode == "emit" {
        let vals: Vec<serde_json::Value> = serde_json::from_str(&input).unwrap();
        for v in vals {
            let mut m = serde_json::Map::new();
            m.insert("k".into(), v);
            print!("{}\u{0}\n", yaml_serde::to_string(&serde_json::Value::Object(m)).unwrap());
        }
    } else if mode == "emitstr" {
        let vals: Vec<String> = serde_json::from_str(&input).unwrap();
        for v in vals {
            print!("{}\u{0}\n", yaml_serde::to_string(&v).unwrap());
        }
    } else if mode == "value" {
        match yaml_serde::from_str::<yaml_serde::Value>(&input) {
            Ok(v) => print!("{}", yaml_serde::to_string(&v).unwrap()),
            Err(e) => print!("ERR {}", e),
        }
    } else if mode == "iter" {
        match yaml_serde::from_str::<IterationFile>(&input) {
            Ok(v) => print!("OK {:?}", v),
            Err(e) => print!("ERR {}", e),
        }
    } else if mode == "dt" {
        let vals: Vec<String> = serde_json::from_str(&input).unwrap();
        for v in vals {
            match v.parse::<chrono::DateTime<chrono::FixedOffset>>() {
                Ok(d) => print!("OK {}\u{0}\n", d.with_timezone(&chrono::Utc).to_rfc3339()),
                Err(e) => print!("ERR {}\u{0}\n", e),
            }
        }
    } else if mode == "json" {
        match yaml_serde::from_str::<serde_json::Value>(&input) {
            Ok(v) => print!("{}", serde_json::to_string(&v).unwrap()),
            Err(e) => print!("ERR {}", e),
        }
    }
}

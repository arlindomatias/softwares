//! What Document Properties shows about a file and its content.

use jiff::Timestamp;
use jiff::tz::TimeZone;
use reader_core::protocol::{Properties, ToWorker};
use reader_core::workspace::Document;
use reader_core::{DocumentId, PageSize};

use crate::state::{State, file_name};

const MILLIMETERS: f32 = 25.4 / 72.0;

pub type Rows = Vec<(&'static str, String)>;

impl State {
    /// Asks for the properties of a document, once for each revision. `None` until
    /// the worker answers.
    pub fn properties(&mut self, id: DocumentId) -> Option<&Properties> {
        let revision = self.workspace.documents.get(&id)?.revision;
        let asked = matches!(&self.properties, Some((d, r, _)) if (*d, *r) == (id, revision));
        if !asked {
            self.properties = Some((id, revision, None));
            self.send([ToWorker::Properties {
                document: id,
                revision,
            }]);
        }
        self.properties.as_ref()?.2.as_ref()
    }
}

/// The rows about the file and those about its content. Empty values are left out.
pub fn rows(document: &Document, page: PageSize, properties: &Properties) -> (Rows, Rows) {
    let folder = document.path.parent().map(|path| path.display());
    let time = |seconds: Option<i64>| seconds.and_then(local_time).unwrap_or_default();
    let file = vec![
        ("Name", file_name(&document.path)),
        ("Folder", folder.map_or_else(String::new, |f| f.to_string())),
        ("Size", file_size(properties.file_size)),
        ("Created", time(properties.file_created)),
        ("Modified", time(properties.file_modified)),
    ];
    let text = |text: &String| text.trim().to_owned();
    let [width, height] = [page.width, page.height].map(|side| (side * MILLIMETERS).round());
    let content = vec![
        ("Title", text(&properties.title)),
        ("Author", text(&properties.author)),
        ("Subject", text(&properties.subject)),
        ("Keywords", text(&properties.keywords)),
        ("Creator", text(&properties.creator)),
        ("Producer", text(&properties.producer)),
        ("Created", pdf_date(&properties.created)),
        ("Modified", pdf_date(&properties.modified)),
        ("PDF version", text(&properties.version)),
        ("Pages", document.pages.len().to_string()),
        ("Page size", format!("{width} x {height} mm")),
    ];
    let filled = |rows: Rows| rows.into_iter().filter(|(_, v)| !v.is_empty()).collect();
    (filled(file), filled(content))
}

fn local_time(seconds: i64) -> Option<String> {
    let time = Timestamp::from_second(seconds).ok()?;
    let time = time.to_zoned_datetime(TimeZone::system());
    Some(time.strftime("%Y-%m-%d %H:%M").to_string())
}

fn file_size(bytes: u64) -> String {
    let (mut size, mut unit) = (bytes as f64, "bytes");
    for next in ["KB", "MB", "GB"] {
        if size < 1000.0 {
            break;
        }
        (size, unit) = (size / 1000.0, next);
    }
    if unit == "bytes" {
        format!("{bytes} bytes")
    } else {
        format!("{size:.1} {unit}")
    }
}

/// Turns `D:20240115103000-03'00'` into `2024-01-15 10:30 (UTC-03:00)`. Every part
/// after the year can be missing. Another form is shown as it is.
fn pdf_date(date: &str) -> String {
    let date = date.trim();
    let rest = date.strip_prefix("D:").unwrap_or(date);
    let count = rest.bytes().take_while(u8::is_ascii_digit).count().min(14);
    let (digits, zone) = rest.split_at(count);
    if count < 4 || count % 2 == 1 {
        return date.into();
    }
    let part = |start: usize| digits.get(start..start + 2);
    let mut text = digits[..4].to_owned();
    for (start, before) in [(4, "-"), (6, "-"), (8, " "), (10, ":")] {
        if let Some(part) = part(start) {
            text.push_str(before);
            text.push_str(part);
        }
    }
    // An hour alone does not read as a time.
    if count == 10 {
        text.push_str(":00");
    }
    let offset: String = zone.chars().filter(char::is_ascii_digit).collect();
    match zone.chars().next() {
        Some('Z') if count > 8 => text.push_str(" (UTC)"),
        Some(sign @ ('+' | '-')) if count > 8 && offset.len() >= 2 => {
            let minutes = offset.get(2..4).unwrap_or("00");
            text.push_str(&format!(" (UTC{sign}{}:{minutes})", &offset[..2]));
        }
        _ => {}
    }
    text
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dates_of_a_pdf_are_readable() {
        for (date, expected) in [
            ("D:20240115103000-03'00'", "2024-01-15 10:30 (UTC-03:00)"),
            ("D:20240115103000+0530", "2024-01-15 10:30 (UTC+05:30)"),
            ("20240115103000Z", "2024-01-15 10:30 (UTC)"),
            ("D:2024011510", "2024-01-15 10:00"),
            ("D:20240115", "2024-01-15"),
            ("D:2024", "2024"),
            ("15 de janeiro \u{e9}", "15 de janeiro \u{e9}"),
            ("D:2024011\u{e9}", "D:2024011\u{e9}"),
            ("", ""),
        ] {
            assert_eq!(pdf_date(date), expected);
        }
    }

    #[test]
    fn sizes_have_a_unit() {
        assert_eq!(file_size(999), "999 bytes");
        assert_eq!(file_size(1_234), "1.2 KB");
        assert_eq!(file_size(2_500_000_000_000), "2500.0 GB");
    }
}

//! Content-free counts and timings, held in memory. Callers can pass only
//! fixed codes, durations and version numbers, so no text or path can enter.

use std::fmt::Write;
use std::time::Duration;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Code {
    Startup,
    AnalysisComplete,
    AnalysisFailed,
    DocumentOpened,
    DocumentOpenFailed,
    DocumentSaved,
    DocumentSaveFailed,
    PreferencesFailed,
    DictionaryFailed,
}

impl Code {
    const ALL: [Code; 9] = [
        Code::Startup,
        Code::AnalysisComplete,
        Code::AnalysisFailed,
        Code::DocumentOpened,
        Code::DocumentOpenFailed,
        Code::DocumentSaved,
        Code::DocumentSaveFailed,
        Code::PreferencesFailed,
        Code::DictionaryFailed,
    ];

    fn name(self) -> &'static str {
        match self {
            Code::Startup => "app.start",
            Code::AnalysisComplete => "analysis.complete",
            Code::AnalysisFailed => "analysis.failed",
            Code::DocumentOpened => "document.open",
            Code::DocumentOpenFailed => "document.open_failed",
            Code::DocumentSaved => "document.save",
            Code::DocumentSaveFailed => "document.save_failed",
            Code::PreferencesFailed => "preferences.failed",
            Code::DictionaryFailed => "dictionary.failed",
        }
    }
}

/// Three numbers. Anything else in the source text is dropped.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Version([u32; 3]);

impl Version {
    pub fn parse(text: &str) -> Self {
        let mut parts = text.split('.').map(|part| part.parse().unwrap_or(0));
        Self([(); 3].map(|()| parts.next().unwrap_or(0)))
    }
}

#[derive(Clone, Copy, Debug, Default)]
struct Tally {
    count: u64,
    total: Duration,
    longest: Duration,
}

#[derive(Clone, Debug)]
pub struct Diagnostics {
    enabled: bool,
    analyzer: Version,
    tallies: [Tally; Code::ALL.len()],
}

impl Diagnostics {
    pub fn new(enabled: bool, analyzer: Version) -> Self {
        Self {
            enabled,
            analyzer,
            tallies: Default::default(),
        }
    }

    pub fn enabled(&self) -> bool {
        self.enabled
    }

    /// Turning it off also forgets what was recorded.
    pub fn set_enabled(&mut self, enabled: bool) {
        self.enabled = enabled;
        if !enabled {
            self.tallies = Default::default();
        }
    }

    pub fn count(&mut self, code: Code) {
        self.time(code, Duration::ZERO);
    }

    pub fn time(&mut self, code: Code, took: Duration) {
        if !self.enabled {
            return;
        }
        let tally = &mut self.tallies[code as usize];
        tally.count += 1;
        tally.total += took;
        tally.longest = tally.longest.max(took);
    }

    /// The whole report, as the user may save it.
    pub fn report(&self, strict_offline: bool) -> String {
        let [major, minor, patch] = Version::parse(env!("CARGO_PKG_VERSION")).0;
        let [a, b, c] = self.analyzer.0;
        let mode = if strict_offline { "on" } else { "off" };
        let mut report = format!(
            "Nativefy diagnostic report\n\
             nativefy {major}.{minor}.{patch}\n\
             analyzer {a}.{b}.{c}\n\
             system {} {}\n\
             strict_offline {mode}\n",
            std::env::consts::OS,
            std::env::consts::ARCH,
        );
        for code in Code::ALL {
            let tally = self.tallies[code as usize];
            let _ = writeln!(
                report,
                "{} count={} total_ms={} longest_ms={}",
                code.name(),
                tally.count,
                tally.total.as_millis(),
                tally.longest.as_millis(),
            );
        }
        report
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lines(diagnostics: &Diagnostics) -> Vec<String> {
        diagnostics
            .report(true)
            .lines()
            .map(str::to_owned)
            .collect()
    }

    #[test]
    fn counts_and_times_are_reported() {
        let mut diagnostics = Diagnostics::new(true, Version::parse("3.2.0"));
        diagnostics.count(Code::Startup);
        diagnostics.time(Code::DocumentSaved, Duration::from_millis(5));
        diagnostics.time(Code::DocumentSaved, Duration::from_millis(2));
        let lines = lines(&diagnostics);
        assert_eq!(lines[2], "analyzer 3.2.0");
        assert_eq!(lines[4], "strict_offline on");
        assert!(lines.contains(&"app.start count=1 total_ms=0 longest_ms=0".to_owned()));
        assert!(lines.contains(&"document.save count=2 total_ms=7 longest_ms=5".to_owned()));
        assert_eq!(lines.len(), 5 + Code::ALL.len());
    }

    #[test]
    fn disabled_records_nothing_and_forgets() {
        let mut diagnostics = Diagnostics::new(true, Version::default());
        diagnostics.count(Code::Startup);
        diagnostics.set_enabled(false);
        diagnostics.count(Code::Startup);
        diagnostics.set_enabled(true);
        assert!(
            lines(&diagnostics)[5..]
                .iter()
                .all(|l| l.contains("count=0 "))
        );
    }

    #[test]
    fn every_code_has_its_own_line() {
        for (index, code) in Code::ALL.into_iter().enumerate() {
            assert_eq!(code as usize, index);
        }
    }

    #[test]
    fn a_version_keeps_numbers_only() {
        assert_eq!(Version::parse("1.2.3"), Version([1, 2, 3]));
        assert_eq!(Version::parse("1.secret./home/x"), Version([1, 0, 0]));
    }
}

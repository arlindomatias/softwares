//! The Harper allowlist. A rule that is not listed here never runs.

use nativefy_core::{Category, Confidence};

/// One analysis rule, as the interface may list it.
pub struct Rule {
    /// The rule ID in findings.
    pub name: &'static str,
    pub capability: &'static str,
    pub category: Category,
    /// From held-out evidence only. See docs/SAFE_RULES_REPORT.md.
    pub confidence: Confidence,
    pub explanation: &'static str,
}

const fn rule(
    name: &'static str,
    capability: &'static str,
    category: Category,
    explanation: &'static str,
) -> Rule {
    let confidence = Confidence::Probable;
    Rule {
        name,
        capability,
        category,
        confidence,
        explanation,
    }
}

/// A rule that passed docs/SAFE_RULES_REPORT.md. Fix all may use it.
const fn high(rule: Rule) -> Rule {
    Rule {
        confidence: Confidence::High,
        ..rule
    }
}

use Category::{Agreement, LexicalContext, Mechanics, VerbAndPhrase};

pub(crate) const SPELLING: &str = "SpellCheck";
pub(crate) const REGIONAL_EXPLANATION: &str =
    "This spelling belongs to another English dialect than the selected one.";

/// Findings of the user's own substitutions. Not a rule to turn off.
pub const SUBSTITUTION: &str = "Substitution";
pub(crate) static SUBSTITUTED: Rule = high(rule(
    SUBSTITUTION,
    "Your substitutions",
    LexicalContext,
    "You chose this replacement in Settings.",
));

/// Order is priority. The first rule on a range names the finding.
pub(crate) static RULES: &[Rule] = &[
    rule(
        "Cant",
        "Apostrophes",
        Mechanics,
        "The contraction of \u{201c}cannot\u{201d} takes an apostrophe.",
    ),
    rule(
        "ModalOf",
        "Verb forms",
        VerbAndPhrase,
        "After a modal verb write \u{201c}have\u{201d}, not \u{201c}of\u{201d}.",
    ),
    rule(
        "SimplePastToPastParticiple",
        "Verb forms",
        VerbAndPhrase,
        "After \u{201c}have\u{201d} or \u{201c}had\u{201d} use the past participle.",
    ),
    rule(
        "DidPast",
        "Verb forms",
        VerbAndPhrase,
        "After \u{201c}did\u{201d} use the base form of the verb.",
    ),
    rule(
        "PronounVerbAgreement",
        "Subject and verb agreement",
        Agreement,
        "The verb does not agree with its pronoun subject.",
    ),
    rule(
        "PronounInflectionBe",
        "Subject and verb agreement",
        Agreement,
        "This form of \u{201c}be\u{201d} does not agree with its pronoun subject.",
    ),
    high(rule(
        "AnA",
        "Articles",
        Agreement,
        "Use \u{201c}an\u{201d} before a vowel sound and \u{201c}a\u{201d} before a consonant sound.",
    )),
    rule(
        "RegularIrregulars",
        "Plurals",
        Agreement,
        "This word has an irregular form.",
    ),
    rule(
        "MassNouns",
        "Plurals",
        Agreement,
        "This noun is uncountable and takes no plural.",
    ),
    rule(
        "AdjectiveDoubleDegree",
        "Comparatives",
        VerbAndPhrase,
        "The adjective is compared twice. Use one comparative form.",
    ),
    rule(
        "MoreBetter",
        "Comparatives",
        VerbAndPhrase,
        "The adjective is compared twice. Use one comparative form.",
    ),
    rule(
        "DependOf",
        "Prepositions",
        VerbAndPhrase,
        "\u{201c}Depend\u{201d} takes \u{201c}on\u{201d}.",
    ),
    rule(
        "Discuss",
        "Prepositions",
        VerbAndPhrase,
        "\u{201c}Discuss\u{201d} takes a direct object without \u{201c}about\u{201d}.",
    ),
    rule(
        "ArriveTo",
        "Prepositions",
        VerbAndPhrase,
        "\u{201c}Arrive\u{201d} takes \u{201c}at\u{201d} or \u{201c}in\u{201d}.",
    ),
    rule(
        "GoodAt",
        "Prepositions",
        VerbAndPhrase,
        "A skill takes \u{201c}good at\u{201d}.",
    ),
    rule(
        "InterestedIn",
        "Prepositions",
        VerbAndPhrase,
        "\u{201c}Interested\u{201d} takes \u{201c}in\u{201d}.",
    ),
    rule(
        "ToTwoToo",
        "Confused words",
        LexicalContext,
        "\u{201c}To\u{201d}, \u{201c}too\u{201d} and \u{201c}two\u{201d} are easily confused.",
    ),
    rule(
        "ThenThan",
        "Confused words",
        LexicalContext,
        "A comparison takes \u{201c}than\u{201d}.",
    ),
    rule(
        "ToLoseTooLoose",
        "Confused words",
        LexicalContext,
        "\u{201c}Lose\u{201d} is the verb. \u{201c}Loose\u{201d} means not tight.",
    ),
    rule(
        "NounVerbConfusion",
        "Confused words",
        LexicalContext,
        "This noun and verb are easily confused. Check which one you mean.",
    ),
    rule(
        "CapitalizePersonalPronouns",
        "Capitalization",
        Mechanics,
        "The pronoun \u{201c}I\u{201d} is always capitalized.",
    ),
    rule(
        "SentenceCapitalization",
        "Capitalization",
        Mechanics,
        "A sentence starts with a capital letter.",
    ),
    rule(
        "OrthographicConsistency",
        "Capitalization",
        Mechanics,
        "This word has a standard capitalization.",
    ),
    high(rule(
        "CommaFixes",
        "Punctuation and spacing",
        Mechanics,
        "Check the spacing around this comma.",
    )),
    high(rule(
        "Spaces",
        "Punctuation and spacing",
        Mechanics,
        "Check the number of spaces here.",
    )),
    high(rule(
        "RepeatedWords",
        "Repeated words",
        Mechanics,
        "The same word appears twice in a row.",
    )),
    rule(
        SPELLING,
        "Spelling",
        Mechanics,
        "This word is not in the dictionary of the selected dialect.",
    ),
];

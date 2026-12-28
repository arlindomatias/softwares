use std::ops::Range;

const STRIDE: usize = 64;

/// Converts between scalar and byte offsets of one text or block.
pub struct OffsetIndex<'a> {
    text: &'a str,
    /// Byte offset of every 64th scalar.
    marks: Vec<usize>,
    scalars: usize,
}

impl<'a> OffsetIndex<'a> {
    pub fn new(text: &'a str) -> Self {
        let mut marks = Vec::new();
        let mut scalars = 0;
        for (byte, _) in text.char_indices() {
            if scalars % STRIDE == 0 {
                marks.push(byte);
            }
            scalars += 1;
        }
        Self {
            text,
            marks,
            scalars,
        }
    }

    /// `None` past the end.
    pub fn byte(&self, scalar: usize) -> Option<usize> {
        if scalar >= self.scalars {
            return (scalar == self.scalars).then_some(self.text.len());
        }
        let mark = self.marks[scalar / STRIDE];
        let (byte, _) = self.text[mark..].char_indices().nth(scalar % STRIDE)?;
        Some(mark + byte)
    }

    /// `None` past the end or inside a scalar.
    pub fn scalar(&self, byte: usize) -> Option<usize> {
        if !self.text.is_char_boundary(byte) {
            return None;
        }
        if byte == self.text.len() {
            return Some(self.scalars);
        }
        let index = self.marks.partition_point(|&mark| mark <= byte) - 1;
        Some(index * STRIDE + self.text[self.marks[index]..byte].chars().count())
    }

    /// For analyzers that report scalar positions.
    pub fn byte_range(&self, scalars: Range<usize>) -> Option<Range<usize>> {
        if scalars.start > scalars.end {
            return None;
        }
        Some(self.byte(scalars.start)?..self.byte(scalars.end)?)
    }
}

#[cfg(test)]
mod tests {
    use super::OffsetIndex;
    use std::ops::Range;

    #[test]
    fn converts_across_marks() {
        let text = "é👨‍👩‍👧\r\n".repeat(40);
        let index = OffsetIndex::new(&text);
        let mut bytes: Vec<usize> = text.char_indices().map(|(byte, _)| byte).collect();
        bytes.push(text.len());
        for (scalar, &byte) in bytes.iter().enumerate() {
            assert_eq!(index.byte(scalar), Some(byte));
            assert_eq!(index.scalar(byte), Some(scalar));
        }
        assert_eq!(index.byte(bytes.len()), None);
        assert_eq!(index.scalar(1), None);
        assert_eq!(index.scalar(text.len() + 1), None);
        assert_eq!(index.byte_range(1..2), Some(2..6));
        assert_eq!(index.byte_range(Range { start: 2, end: 1 }), None);
    }

    #[test]
    fn empty_text() {
        let index = OffsetIndex::new("");
        assert_eq!(index.byte(0), Some(0));
        assert_eq!(index.scalar(0), Some(0));
        assert_eq!(index.byte(1), None);
    }
}

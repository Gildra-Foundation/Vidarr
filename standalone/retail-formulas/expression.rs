//! Numeric SimC APL subset, with operands bound to slots at preparation time.
//! No symbol lookup or heap allocation during evaluation.
#[derive(Clone, Debug, PartialEq)]
pub enum Error {
    Syntax,
    Unknown(String),
    Depth,
    InvalidValue,
}
#[derive(Clone, Copy, Debug, PartialEq)]
enum Op {
    Or,
    Xor,
    And,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    Min,
    Max,
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    Abs,
    Not,
    Neg,
    Floor,
    Ceil,
}
use Op::*;
const OPERATORS: &[(&str, Op, u8)] = &[
    ("||", Or, 1),
    ("|", Or, 1),
    ("^^", Xor, 2),
    ("^", Xor, 2),
    ("&&", And, 3),
    ("&", And, 3),
    ("==", Eq, 4),
    ("=", Eq, 4),
    ("!=", Ne, 4),
    ("<=", Le, 4),
    (">=", Ge, 4),
    ("<?", Max, 5),
    (">?", Min, 5),
    ("<", Lt, 4),
    (">", Gt, 4),
    ("+", Add, 6),
    ("-", Sub, 6),
    ("*", Mul, 7),
    ("%%", Rem, 7),
    ("%", Div, 7),
];
#[derive(Debug, Clone, Copy)]
enum Node {
    Number(f64),
    Slot(usize),
    Unary(Op, usize),
    Binary(Op, usize, usize),
}
#[derive(Debug)]
pub struct Expression(Vec<Node>);
struct Parser<'a, F> {
    text: &'a str,
    bind: F,
    nodes: Vec<Node>,
}

impl<F: FnMut(&str) -> Option<usize>> Parser<'_, F> {
    fn take(&mut self, pattern: &str) -> bool {
        if let Some(t) = self.text.strip_prefix(pattern) {
            self.text = t;
            true
        } else {
            false
        }
    }
    fn push(&mut self, node: Node) -> usize {
        self.nodes.push(node);
        self.nodes.len() - 1
    }
    fn parse(&mut self, min: u8, depth: usize) -> Result<usize, Error> {
        if depth >= 128 {
            return Err(Error::Depth);
        }
        let first = self.text.as_bytes().first().copied().ok_or(Error::Syntax)?;
        let mut left = match first {
            b'(' => {
                self.text = &self.text[1..];
                let inner = self.parse(1, depth + 1)?;
                if !self.take(")") {
                    return Err(Error::Syntax);
                }
                inner
            }
            b'!' | b'@' | b'-' | b'+' => {
                self.text = &self.text[1..];
                let inner = self.parse(8, depth + 1)?;
                match first {
                    b'+' => inner,
                    b'-' => self.push(Node::Unary(Neg, inner)),
                    b'!' => self.push(Node::Unary(Not, inner)),
                    _ => self.push(Node::Unary(Abs, inner)),
                }
            }
            b'0'..=b'9' => {
                let end = self
                    .text
                    .bytes()
                    .take_while(|c| c.is_ascii_digit() || *c == b'.')
                    .count();
                let value = self.text[..end].parse::<f64>().map_err(|_| Error::Syntax)?;
                self.text = &self.text[end..];
                if !value.is_finite() {
                    return Err(Error::InvalidValue);
                }
                self.push(Node::Number(value))
            }
            b'a'..=b'z' | b'A'..=b'Z' => {
                let end = self
                    .text
                    .bytes()
                    .take_while(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'_'))
                    .count();
                let name = &self.text[..end];
                self.text = &self.text[end..];
                if name.eq_ignore_ascii_case("floor") || name.eq_ignore_ascii_case("ceil") {
                    if !self.take("(") {
                        return Err(Error::Syntax);
                    }
                    let child = self.parse(1, depth + 1)?;
                    if !self.take(")") {
                        return Err(Error::Syntax);
                    }
                    self.push(Node::Unary(
                        if name.eq_ignore_ascii_case("floor") {
                            Floor
                        } else {
                            Ceil
                        },
                        child,
                    ))
                } else {
                    let slot = (self.bind)(name).ok_or_else(|| Error::Unknown(name.to_owned()))?;
                    self.push(Node::Slot(slot))
                }
            }
            _ => return Err(Error::Syntax),
        };
        while let Some(&(token, op, priority)) =
            OPERATORS.iter().find(|(t, _, _)| self.text.starts_with(t))
        {
            if priority < min {
                break;
            }
            self.text = &self.text[token.len()..];
            let right = self.parse(priority + 1, depth + 1)?;
            left = self.push(Node::Binary(op, left, right));
        }
        Ok(left)
    }
}

impl Expression {
    pub fn compile(text: &str, bind: impl FnMut(&str) -> Option<usize>) -> Result<Self, Error> {
        let mut parser = Parser {
            text,
            bind,
            nodes: Vec::new(),
        };
        parser.parse(1, 0)?;
        if !parser.text.is_empty() {
            return Err(Error::Syntax);
        }
        let mut heights = Vec::new();
        for node in &parser.nodes {
            let h = match *node {
                Node::Binary(_, a, b) => 1 + usize::max(heights[a], heights[b]),
                Node::Unary(_, a) => 1 + heights[a],
                _ => 1,
            };
            if h > 128 {
                return Err(Error::Depth);
            }
            heights.push(h);
        }
        Ok(Self(parser.nodes))
    }
    pub fn evaluate(&self, slots: &[f64]) -> Result<f64, Error> {
        self.eval(self.0.len() - 1, slots)
    }
    fn eval(&self, i: usize, slots: &[f64]) -> Result<f64, Error> {
        let flag = |x: bool| if x { 1. } else { 0. };
        let result = match self.0[i] {
            Node::Number(v) => v,
            Node::Slot(k) => *slots.get(k).ok_or(Error::InvalidValue)?,
            Node::Unary(op, k) => {
                let x = self.eval(k, slots)?;
                match op {
                    Abs => x.abs(),
                    Not => flag(x == 0.),
                    Neg => -x,
                    Floor => x.floor(),
                    Ceil => x.ceil(),
                    _ => unreachable!(),
                }
            }
            Node::Binary(op, l, r) => {
                let x = self.eval(l, slots)?;
                if op == Or && x != 0. {
                    return Ok(1.);
                }
                if op == And && x == 0. {
                    return Ok(0.);
                }
                let y = self.eval(r, slots)?;
                match op {
                    And | Or => flag(y != 0.),
                    Xor => flag((x != 0.) ^ (y != 0.)),
                    Eq => flag(x == y),
                    Ne => flag(x != y),
                    Lt => flag(x < y),
                    Le => flag(x <= y),
                    Gt => flag(x > y),
                    Ge => flag(x >= y),
                    Min => x.min(y),
                    Max => x.max(y),
                    Add => x + y,
                    Sub => x - y,
                    Mul => x * y,
                    Div => x / y,
                    Rem => x % y,
                    _ => unreachable!(),
                }
            }
        };
        if result.is_finite() {
            Ok(result)
        } else {
            Err(Error::InvalidValue)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn constant(s: &str) -> Result<f64, Error> {
        Expression::compile(s, |_| None)?.evaluate(&[])
    }
    #[test]
    fn arithmetic_and_logical_precedence() {
        for (s, y) in [
            ("2+3*4", 14.),
            ("8%2%2", 2.),
            ("17%%5", 2.),
            ("floor(5%2)+ceil(1.1)", 4.),
            ("4<?6", 6.),
            ("4>?6", 4.),
            ("0&1%0", 0.),
            ("1|1%0", 1.),
            ("0|!0&1", 1.),
            ("1^1&0", 1.),
            ("@(-3)+2", 5.),
            ("2+3>?4=4", 1.),
        ] {
            assert_eq!(constant(s), Ok(y), "{s}");
        }
    }
    #[test]
    fn invalid_inputs_fail_explicitly() {
        for s in [
            "",
            "1+",
            "2/3",
            "(1",
            "1)",
            "1%0",
            "1..2",
            "1|missing",
            "1&&&2",
        ] {
            assert!(constant(s).is_err(), "{s}");
        }
        assert_eq!(constant(&("1+".repeat(200) + "1")), Err(Error::Depth));
    }
}

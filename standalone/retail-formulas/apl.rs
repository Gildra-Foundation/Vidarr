//! Compile action priorities once. The caller binds operands, action-specific
//! options and availability to its actor implementation.
use retail_combat::expression::{Error, Expression};
use std::collections::HashMap;

#[derive(Debug)]
pub struct Policy<A> {
    groups: Vec<Vec<Rule<A>>>,
    start: usize,
}
#[derive(Debug)]
struct Rule<A> {
    guard: Option<Expression>,
    op: Op<A>,
}
#[derive(Debug)]
enum Op<A> {
    Cast(A),
    Call(usize, bool),
    Set(usize, Expression, Option<(Expression, Expression)>),
}

impl<A: Copy> Policy<A> {
    pub fn prepare(
        spec: u16,
        root: &str,
        operand: impl FnMut(&'static str, &str) -> Option<usize>,
        action: impl FnMut(&'static str, &[(&'static str, &'static str)]) -> Option<A>,
    ) -> Result<Self, Error> {
        let id = spec.to_string();
        let rows = include_str!("apl.tsv").lines().skip(1).filter_map(|line| {
            let mut fields = line.split('\t');
            if fields.next() != Some(id.as_str()) {
                return None;
            }
            fields.next()?;
            Some((
                fields.next()?,
                fields.next()?,
                fields.next()?,
                fields.next()?,
            ))
        });
        Self::from_rows(rows, root, operand, action)
    }

    pub(crate) fn from_rows(
        rows: impl IntoIterator<Item = (&'static str, &'static str, &'static str, &'static str)>,
        root: &str,
        mut operand: impl FnMut(&'static str, &str) -> Option<usize>,
        mut action: impl FnMut(&'static str, &[(&'static str, &'static str)]) -> Option<A>,
    ) -> Result<Self, Error> {
        let mut ids = HashMap::new();
        let mut source: Vec<Vec<_>> = vec![];
        for (group, mode, name, opts) in rows {
            let index = *ids.entry(group).or_insert_with(|| {
                source.push(vec![]);
                source.len() - 1
            });
            match mode {
                "=" => source[index].clear(),
                "+=" => {}
                _ => return Err(Error::Syntax),
            }
            source[index].push((name, opts));
        }
        let lookup = |name: &str| {
            ids.get(name)
                .copied()
                .ok_or_else(|| Error::Unknown(name.into()))
        };
        let start = lookup(root)?;
        let mut groups = Vec::with_capacity(source.len());
        groups.resize_with(source.len(), Vec::new);
        let mut pending = vec![start];
        while let Some(i) = pending.pop() {
            if !groups[i].is_empty() {
                continue;
            }
            for &(name, opts) in &source[i] {
                let mut slot = |key: &str| operand(name, key);
                let mut options = vec![];
                for field in opts.split(',').filter(|v| *v != "-") {
                    let pair = field.split_once('=').ok_or(Error::Syntax)?;
                    if options.iter().any(|&(k, _)| k == pair.0) {
                        return Err(Error::Syntax);
                    }
                    options.push(pair);
                }
                let mut take = |key: &str| {
                    options
                        .iter()
                        .position(|&(k, _)| k == key)
                        .map(|p| options.remove(p).1)
                };
                let guard = take("if")
                    .map(|v| Expression::compile(v, &mut slot))
                    .transpose()?;
                let op = match name {
                    "call_action_list" | "run_action_list" => {
                        let next = lookup(take("name").ok_or(Error::Syntax)?)?;
                        if !options.is_empty() {
                            return Err(Error::Syntax);
                        }
                        pending.push(next);
                        Op::Call(next, name == "run_action_list")
                    }
                    "variable" => {
                        let target = format!("variable.{}", take("name").ok_or(Error::Syntax)?);
                        let dest = slot(&target).ok_or(Error::Unknown(target))?;
                        let value =
                            Expression::compile(take("value").ok_or(Error::Syntax)?, &mut slot)?;
                        let alt = match take("op") {
                            None | Some("set") => None,
                            Some("setif") => Some((
                                Expression::compile(
                                    take("condition").ok_or(Error::Syntax)?,
                                    &mut slot,
                                )?,
                                Expression::compile(
                                    take("value_else").ok_or(Error::Syntax)?,
                                    &mut slot,
                                )?,
                            )),
                            _ => return Err(Error::Syntax),
                        };
                        if !options.is_empty() {
                            return Err(Error::Syntax);
                        }
                        Op::Set(dest, value, alt)
                    }
                    _ => Op::Cast(
                        action(name, &options)
                            .ok_or_else(|| Error::Unknown(format!("{name} {options:?}")))?,
                    ),
                };
                groups[i].push(Rule { guard, op });
            }
        }
        Ok(Self { groups, start })
    }
    pub fn choose(
        &self,
        slots: &mut [f64],
        mut ready: impl FnMut(A) -> bool,
    ) -> Result<Option<A>, Error> {
        self.visit(self.start, slots, &mut ready, 0)
    }
    fn visit(
        &self,
        i: usize,
        slots: &mut [f64],
        ready: &mut impl FnMut(A) -> bool,
        depth: usize,
    ) -> Result<Option<A>, Error> {
        if depth >= self.groups.len().min(64) {
            return Err(Error::Depth);
        }
        for rule in &self.groups[i] {
            // Unavailable skills can have undefined local inputs (e.g. racial cooldown).
            if let Op::Cast(a) = &rule.op {
                if !ready(*a) {
                    continue;
                }
            }
            if let Some(expr) = &rule.guard {
                if expr.evaluate(slots)? == 0. {
                    continue;
                }
            }
            match &rule.op {
                Op::Cast(a) => return Ok(Some(*a)),
                Op::Call(next, stop) => {
                    let result = self.visit(*next, slots, ready, depth + 1)?;
                    if *stop || result.is_some() {
                        return Ok(result);
                    }
                }
                Op::Set(dest, value, alt) => {
                    let expr = match alt {
                        Some((test, no)) if test.evaluate(slots)? == 0. => no,
                        _ => value,
                    };
                    let result = expr.evaluate(slots)?;
                    *slots.get_mut(*dest).ok_or(Error::InvalidValue)? = result;
                }
            }
        }
        Ok(None)
    }
}

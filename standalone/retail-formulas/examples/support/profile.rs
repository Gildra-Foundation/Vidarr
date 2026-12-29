use retail_formulas::fury::profile::{Control, StaticProfile};
use std::io;

pub fn checked(control: Control, input: &str) -> io::Result<StaticProfile> {
    control.load_static(input).map_err(|issues| {
        let detail = issues
            .iter()
            .map(|issue| format!("{issue:?}"))
            .collect::<Vec<_>>()
            .join(", ");
        io::Error::new(
            io::ErrorKind::InvalidInput,
            format!("Rejected {control:?} before scoring [{detail}]"),
        )
    })
}

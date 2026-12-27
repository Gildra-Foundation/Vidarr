//! Print the roster or inspect one action list.
use retail_formulas::{
    roster::{get, Role},
    spec, spell, ROSTER,
};

fn main() -> Result<(), String> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    if let [op, id] = args.as_slice() {
        let id = id.parse::<u16>().map_err(|_| "invalid spec")?;
        if op == "--actions" {
            let r = get(id).map_err(|_| "unknown spec")?;
            println!("action\tspell_candidates");
            for a in r.actions {
                println!(
                    "{}\t{}",
                    a.name,
                    a.candidates
                        .iter()
                        .map(|id| id.to_string())
                        .collect::<Vec<_>>()
                        .join(",")
                );
            }
            return Ok(());
        }
    }
    if !args.is_empty() {
        return Err("Expected --actions ID".into());
    }
    println!("# Каркас специализаций Retail\n");
    println!("Две способности задают начальную область работы. Число записей талантов и рун со spell ID и строк списка приоритетов отражает наличие данных. Доступность способностей и исполнение ротации проверяются отдельно. Прочерк означает отсутствие импортированной ротации.\n");
    println!("| ID | Специализация | Роль | Стат | Ресурсы | Способности | Таланты | Строки приоритетов | Механика |");
    println!("|---:|---|---|---|---|---|---:|---:|---|");
    let mut rows: Vec<_> = ROSTER.iter().collect();
    rows.sort_by_key(|r| (spec(r.id).unwrap().class, r.id));
    for r in rows {
        let role = match r.role {
            Role::Damage => "Урон",
            Role::Tank => "Танк",
            Role::Healer => "Лекарь",
        };
        let resources = r
            .resources
            .iter()
            .map(|x| format!("{x:?}"))
            .collect::<Vec<_>>()
            .join(", ");
        let anchors = r
            .anchors
            .map(|id| {
                format!(
                    "{} ({id})",
                    spell(id).unwrap().name.split(" (desc=").next().unwrap()
                )
            })
            .join(", ");
        let count = if r.priority_rows == 0 {
            "—".to_string()
        } else {
            r.priority_rows.to_string()
        };
        println!(
            "| {} | {} | {} | {:?} | {} | {} | {} | {} | {} |",
            r.id,
            spec(r.id).unwrap().name.replace('_', " "),
            role,
            r.primary,
            resources,
            anchors,
            r.talents.len(),
            count,
            r.mechanic
        );
    }
    Ok(())
}

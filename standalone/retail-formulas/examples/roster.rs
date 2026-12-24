//! Print the roster, inspect one action list, or classify a single talent import.
use retail_formulas::{
    roster::{get, Build, Model, Role},
    spec, spell, ROSTER,
};
use std::io::Read;

fn main() -> Result<(), String> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    if let [op, id] = args.as_slice() {
        let id = id.parse::<u16>().map_err(|_| "invalid spec")?;
        if op == "--route" {
            let mut profile = String::new();
            std::io::stdin()
                .read_to_string(&mut profile)
                .map_err(|e| e.to_string())?;
            println!(
                "{}",
                match get(id).ok().and_then(|r| r.prepare(&profile)) {
                    Some(Build::Slayer { mid2: true, .. }) => "slayer_mid2",
                    Some(Build::Slayer { mid2: false, .. }) => "slayer",
                    Some(Build::Sentinel(_)) => "sentinel",
                    None => "external",
                }
            );
            return Ok(());
        }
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
        return Err("Expected --actions ID or --route ID".into());
    }
    println!("# Каркас специализаций Retail\n");
    println!("Целевая метрика для всех ролей — исходящий урон. В столбце «Модель» указаны частичные реализации. SimC означает внешний отбор. Каждая пятёрка требует проверки SimC.\n");
    println!("Две способности задают начальную область работы. Число записей талантов и рун со spell ID и строк списка приоритетов отражает наличие данных. Доступность способностей и исполнение ротации проверяются отдельно. Прочерк означает отсутствие импортированной ротации.\n");
    println!("| ID | Специализация | Роль | Стат | Ресурсы | Способности | Таланты | Строки приоритетов | Модель | Механика |");
    println!("|---:|---|---|---|---|---|---:|---:|---|---|");
    let mut rows: Vec<_> = ROSTER.iter().collect();
    rows.sort_by_key(|r| (spec(r.id).unwrap().class, r.id));
    for r in rows {
        let role = match r.role {
            Role::Damage => "Урон",
            Role::Tank => "Танк",
            Role::Healer => "Лекарь",
        };
        let model = match r.model() {
            Model::Slayer => "Slayer",
            Model::Sentinel => "Sentinel",
            Model::External => "SimC",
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
            "| {} | {} | {} | {:?} | {} | {} | {} | {} | {} | {} |",
            r.id,
            spec(r.id).unwrap().name.replace('_', " "),
            role,
            r.primary,
            resources,
            anchors,
            r.talents.len(),
            count,
            model,
            r.mechanic
        );
    }
    Ok(())
}

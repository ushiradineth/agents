# Design, prototype or plan

1. Read the current constraints and callers with `how`. Distinguish a product choice from an
   empirical question.
2. Use `architect` for new ownership, interfaces or state modeling. Answer uncertain behavior,
   performance or layout with the smallest disposable prototype and an observable comparison. Use
   `arena` when competing implementations would materially inform the decision.
3. If implementation is requested, apply the build-now or plan-first gate in `jiyu-mode`. When it
   says build now, continue in this session with the chosen shape.
4. If the gate or the user calls for a plan, use the plan format in `jiyu-mode`. Include the settled
   design, dependency order, verifiable units, validation commands and real stop conditions. Resolve
   observable unknowns first. Return the plan and stop before implementation.

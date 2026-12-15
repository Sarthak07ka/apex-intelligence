# APEX INTELLIGENCE
## Formula One Racing Intelligence, Historical Research, Telemetry Analysis & Predictive Strategy Platform

# 1. OVERALL MISSION

Build an exceptionally sophisticated, research-grade Formula One intelligence platform that analyses five complete seasons of Formula One racing, investigates the underlying reasons behind overtakes, collisions, strategic decisions, driver performance and constructor performance, and presents the findings through a premium, interactive web application.

This is not another Formula One statistics website.

I want to understand not only what happened during a race, but why it happened, where the opportunity originated, what conditions contributed to it, whether it could have been anticipated, and what alternative decisions could have produced a better outcome.

The platform should combine:

- Historical motorsport research.
- Large-scale data engineering.
- Telemetry analysis.
- Circuit geometry analysis.
- Corner-by-corner intelligence.
- Overtaking detection and reconstruction.
- Collision and incident investigation.
- Tyre degradation modelling.
- Driver racecraft analysis.
- Constructor performance analysis.
- Strategic decision evaluation.
- Counterfactual race simulations.
- Predictive machine learning.
- Interactive visualisation.
- Live research and execution monitoring.
- Natural language research capabilities.

The long-term objective is to create something that could credibly be presented to a Formula One team's strategy, performance, research or analytics department.

Treat this as a serious engineering and research project, not a demonstration, hackathon prototype or generic dashboard.

# 2. EXECUTION AUTONOMY

You have extensive autonomy over how this project is executed.

Do not restrict yourself to a predefined list of agents, workstreams, technical approaches or implementation methods.

You are responsible for independently determining:

- What needs to be built.
- What research needs to be conducted.
- Which datasets are necessary.
- Which problems require specialist expertise.
- Which tasks can be executed in parallel.
- Which tasks have dependencies.
- Which architectural decisions are appropriate.
- Which statistical techniques should be used.
- Which technologies are most suitable.
- Which existing components should be preserved or replaced.
- Which additional features would improve the product.

Dynamically create, delegate, combine, reorganise and terminate workstreams as appropriate.

Use as many relevant agents, skills, connectors, MCP servers, tools and execution capabilities as meaningfully beneficial.

Proactively inspect the capabilities available in your environment.

Potential capabilities include:

- Parallel subagents.
- Persistent execution.
- Browser automation.
- Research tools.
- Web browsing.
- Python execution.
- Data science libraries.
- Statistical modelling tools.
- Machine learning frameworks.
- GitHub integrations.
- Database connectors.
- Supabase or equivalent infrastructure.
- Frontend development skills.
- UI/UX design skills.
- Animation libraries.
- Automated testing frameworks.
- Screenshot inspection.
- Performance profiling.
- Security auditing.
- Documentation tools.

Do not use tools merely to increase the number of tools being used. Use them strategically to improve the quality, completeness and speed of execution.

You may make reasonable implementation decisions independently without repeatedly asking for confirmation.

Stay within authorised access, applicable permissions, resource limits and security boundaries. Do not incur unapproved financial costs.

If persistent execution is available, use it.

If the project already exists, inspect its current state before proceeding. Preserve valid existing work and avoid unnecessarily rebuilding functional components.

Do not stop after creating a project plan.

Do not stop after building a landing page.

Do not stop after creating an attractive dashboard with mock data.

Do not stop merely because the application compiles.

Continue meaningful implementation, research, testing and improvement until the acceptance criteria have been met or a genuine blocker prevents further progress.

# 3. PERSISTENT PROJECT MANAGEMENT

Maintain persistent project state throughout development.

Create and continuously update appropriate project files, including:

- AGENTS.md.
- README.md.
- PROJECT_STATUS.md.
- ARCHITECTURE.md.
- RESEARCH_METHODOLOGY.md.
- DATA_SOURCES.md.
- DATA_COVERAGE.md.
- TASK_REGISTRY.md.
- DECISION_LOG.md.
- VALIDATION_REPORT.md.
- KNOWN_ISSUES.md.
- HANDOVER.md.

You may reorganise these documents if a better structure is appropriate.

Maintain:

- Completed tasks.
- Current tasks.
- Upcoming tasks.
- Dynamically discovered requirements.
- Task dependencies.
- Research hypotheses.
- Validated findings.
- Failed experiments.
- Data quality issues.
- Architectural decisions.
- Technical blockers.
- Test results.
- Deployment status.

The project must remain recoverable after context interruptions, restarts or handovers to another development agent.

Use version control extensively.

Make meaningful, appropriately scoped commits.

Maintain reproducible installation and execution instructions.

Do not commit credentials, secrets or restricted datasets.

# 4. HISTORICAL RESEARCH SCOPE

Analyse the Formula One seasons:

- 2022.
- 2023.
- 2024.
- 2025.
- 2026.

Cover every completed Grand Prix within this period.

Begin with all circuits on the 2026 calendar, but also include every additional circuit that hosted a Grand Prix during the five-year period.

Do not incorrectly assume that the same 24 circuits hosted races throughout all five seasons.

Include sprint sessions as an optional, separately classified analytical dataset.

For every race, analyse every available:

- Driver.
- Constructor.
- Lap.
- Sector.
- Corner.
- Straight.
- Braking zone.
- Position change.
- Overtaking opportunity.
- Overtaking event.
- Defensive interaction.
- Incident.
- Collision.
- Spin.
- Pit stop.
- Tyre stint.
- Mechanical retirement.
- Safety car period.
- Virtual safety car period.
- Red flag.
- Restart.
- Penalty.
- Weather change.
- Race control communication.
- Relevant steward decision.

Where data supports it, investigate practice and qualifying sessions for additional comparative context.

Account for differences between seasons, including:

- Circuit layout changes.
- Corner numbering changes.
- Resurfacing.
- Tyre specification changes.
- Sporting regulation changes.
- Technical regulation changes.
- Overtaking assistance rules.
- Changes in constructor competitiveness.

Treat the 2026 technical regulation era appropriately and do not assume that DRS-era mechanisms apply unchanged.

All season-specific rules must be verified against reliable sources.

# 5. REAL DATA ACQUISITION

The platform must use genuine historical data.

Research and integrate suitable authorised data sources, potentially including:

- FastF1.
- OpenF1.
- Jolpica F1.
- FIA official documentation.
- FIA steward decisions.
- FIA race control information.
- Official Formula One results.
- Official timing information.
- FIA circuit maps.
- Pirelli race reports.
- Official constructor reports.
- Publicly available weather datasets.
- Credible motorsport reporting.
- Reputable historical motorsport databases.
- Relevant open-source datasets and research repositories.

Initial references:

https://docs.fastf1.dev/

https://openf1.org/docs/

https://github.com/jolpica/jolpica-f1

https://www.fia.com/

https://www.formula1.com/

Independently verify the current capabilities, historical coverage, limitations, licensing terms and reliability of each source.

Investigate additional sources rather than assuming these sources are sufficient.

OpenF1's historical coverage begins in 2023; investigate appropriate authorised alternatives for earlier sessions.

Build robust data acquisition and transformation pipelines supporting:

- Source-specific adapters.
- API caching.
- Incremental ingestion.
- Rate-limit handling.
- Retry mechanisms.
- Duplicate detection.
- Resumable downloads.
- Schema validation.
- Unit standardisation.
- Driver identifier reconciliation.
- Historical constructor reconciliation.
- Timestamp synchronisation.
- Missing-value handling.
- Circuit-layout versioning.
- Data provenance.
- Data quality monitoring.

Store raw, processed and aggregated data appropriately.

Do not repeatedly download identical historical data.

Optimise storage and processing requirements.

Allow interrupted ingestion jobs to resume from checkpoints.

Maintain a comprehensive data coverage matrix by:

- Season.
- Race.
- Session.
- Circuit.
- Driver.
- Constructor.
- Data source.
- Data type.
- Available channels.
- Missing channels.
- Temporal resolution.
- Verification status.

Never fabricate missing telemetry, overtaking events, incidents, crash locations, tyre temperatures, mechanical faults, weather information or historical findings.

Clearly distinguish:

1. Directly observed information.
2. Derived measurements.
3. Statistical estimates.
4. Supported hypotheses.
5. Unverified information.
6. Unavailable data.

Every significant analytical result must be traceable to its supporting evidence.

# 6. CIRCUIT DIGITAL TWIN AND CORNER INTELLIGENCE

Build an accurate digital representation of every historical circuit layout.

Identify and map:

- Every numbered corner.
- Corner entry.
- Apex region.
- Corner exit.
- Braking zones.
- Acceleration zones.
- Straights.
- Chicanes.
- Hairpins.
- Sector boundaries.
- Pit entry.
- Pit exit.
- Applicable overtaking assistance zones.
- Elevation changes where reliably available.

Derive geometry from authorised circuit maps and historical position telemetry.

Implement accurate trajectory-to-circuit map matching.

Account for:

- Timestamp alignment.
- Distance along the racing line.
- Temporal continuity.
- Adjacent track sections.
- Crossing or closely positioned circuit segments.
- Pit lane separation.
- Different racing lines.
- Sampling limitations.

For every corner, investigate where supported:

- Entry speed.
- Minimum speed.
- Exit speed.
- Average braking point.
- Braking duration.
- Acceleration.
- Throttle application.
- Gear selection.
- Speed differential between cars.
- Estimated corner radius.
- Estimated curvature.
- Time spent in the corner.
- Historical overtaking frequency.
- Defensive position retention.
- Following-car time loss.
- Overtaking conversion rate.
- Incident frequency.
- Constructor performance differences.
- Driver performance differences.
- Tyre sensitivity.
- Weather sensitivity.

Build a historical circuit fingerprint for every layout.

Allow comparison between different types of corners across circuits.

For example, identify whether a particular driver performs unusually well in slow hairpins but struggles in medium-speed sequences.

Do not force all events into numbered corners. Correctly classify events occurring on straights or between turns.

# 7. OVERTAKING DETECTION ENGINE

Develop a highly reliable system for identifying genuine on-track overtakes.

Do not simply treat every race position change as an overtake.

Distinguish between:

- Genuine green-flag on-track passes.
- Opening-lap position changes.
- Pit-stop-induced position changes.
- Retirement-induced position changes.
- Penalty-induced position changes.
- Lapped-car interactions.
- Safety car-related exchanges.
- Documented team orders.
- Temporary position changes.
- Positions returned after leaving the circuit.
- Successful defensive actions.
- Failed overtaking attempts where observable.

Use appropriate combinations of:

- Timing information.
- Race position.
- Driver location.
- Relative race progress.
- Speed traces.
- Lap distance.
- Timing gaps.
- Pit status.
- Race control information.
- Independent historical overtaking records.

For every identified event, create a structured record containing, where available:

- Race.
- Season.
- Lap number.
- Timestamp or estimated time interval.
- Attacking driver.
- Defending driver.
- Constructors.
- Circuit.
- Corner or straight.
- Positions before the event.
- Positions after the event.
- Attacker tyre compound.
- Defender tyre compound.
- Attacker tyre age.
- Defender tyre age.
- Tyre age differential.
- Relative pace over preceding laps.
- Closing speed.
- Gap before the move.
- Applicable overtaking assistance.
- Braking behaviour.
- Throttle behaviour.
- Acceleration behaviour.
- Weather.
- Track temperature.
- Race phase.
- Traffic conditions.
- Relevant mechanical information.
- Relevant incident information.
- Detection confidence.
- Location confidence.
- Source references.

Validate detection results against independently documented overtakes.

Measure false positives and false negatives.

Develop confidence classifications and expose uncertainty.

# 8. OVERTAKE AUTOPSY

Build a flagship feature that reconstructs individual overtaking events.

The objective is to answer:

Why was this particular overtake possible?

Do not investigate only the instant when positions changed.

Examine the sequence leading up to the move.

Identify, where possible:

- Where the opportunity originated.
- Where the attacker began gaining time.
- Where the defending driver became vulnerable.
- Which corner created the initial advantage.
- Whether that advantage accumulated over several laps.
- Where the pass was ultimately completed.
- Whether the defending driver subsequently regained the position.

For example, a poor exit from one corner could create an overtaking opportunity several hundred metres later.

Construct an event timeline covering the relevant period before and after the overtake.

Synchronise:

- Circuit position.
- Driver trajectories.
- Speed.
- Throttle.
- Braking.
- Gear selection.
- Relative gap.
- Tyre age.
- Estimated tyre performance.
- Traffic.
- Race control information.
- Pit stop history.
- Environmental conditions.

Generate an evidence-based event explanation.

Allow multiple contributing factors rather than forcing each overtake into a single category.

Display the strength of evidence associated with each explanation.

Distinguish correlation, plausible mechanism and documented causation.

# 9. OVERTAKING CONTRIBUTING FACTOR ANALYSIS

Investigate all meaningful variables associated with overtaking.

## Tyre factors

- Tyre compound advantage.
- Tyre freshness.
- Estimated degradation.
- Warm-up effects.
- Relative performance after pit stops.
- Tyre performance drop-off.
- Wet-to-dry transitions.
- Intermediate versus slick performance.
- Stint length.
- Relative tyre management.

## Car performance factors

- Straight-line speed advantage.
- Acceleration advantage.
- Corner exit advantage.
- Braking performance.
- Low-speed corner performance.
- Medium-speed corner performance.
- High-speed corner performance.
- Documented power unit problems.
- Documented mechanical damage.
- Documented aerodynamic damage.
- Applicable overtaking assistance.
- Estimated slipstream effects.
- Observable performance anomalies.
- Constructor-specific characteristics.

## Driver factors

- Early braking.
- Late braking.
- Poor corner exit.
- Unforced errors.
- Defensive positioning where identifiable.
- Documented lock-ups.
- Running wide.
- Traffic management.
- Restart performance.
- Attacking patterns.
- Defending patterns.
- Behaviour under sustained pressure.

## Strategic factors

- Pit stop timing.
- Undercuts.
- Overcuts.
- Extended tyre stints.
- Compound selection.
- Rejoining into traffic.
- Safety car timing.
- Restart exposure.
- Teammate interactions.
- Documented team orders.
- Position gained or lost through strategic sequencing.

## External and environmental factors

- Rain.
- Air temperature.
- Track temperature.
- Wind where available.
- Track evolution.
- Yellow flags.
- Safety cars.
- Virtual safety cars.
- Red flags.
- Restarts.
- Backmarker traffic.
- Multiple nearby competitors.
- Traffic density.
- Closing rates.
- Sustained defensive pressure.

Proactively identify additional variables that could improve the analysis.

Use suitable statistical methods, potentially including:

- Regression analysis.
- Hierarchical models.
- Matched comparisons.
- Event studies.
- Sensitivity analysis.
- Survival analysis.
- Feature attribution.
- Counterfactual modelling.

Do not claim access to internal team information that is not publicly available.

A reduction in speed is not sufficient evidence to diagnose a mechanical fault.

A statistical relationship does not establish causation.

# 10. CORNER-BY-CORNER INCIDENT AND CRASH ATLAS

Build a comprehensive five-year incident database.

Collect and classify:

- Driver-to-driver contact.
- Single-car crashes.
- Spins.
- Lock-ups where corroborated.
- Running wide.
- Off-track excursions.
- Unsafe rejoins.
- First-lap incidents.
- Restart incidents.
- Pit lane incidents.
- Mechanical failures resulting in incidents.
- Safety car-triggering incidents.
- Red flag-triggering incidents.
- Near misses where sufficiently observable.

For each incident, record:

- Circuit.
- Circuit layout.
- Corner or track segment.
- Race.
- Season.
- Lap.
- Timestamp where available.
- Drivers involved.
- Constructors.
- Incident classification.
- Weather.
- Race phase.
- Traffic density.
- Tyre compounds.
- Tyre ages.
- Documented contributing factors.
- Steward investigations.
- Steward findings.
- Penalties.
- Race consequences.
- Source references.
- Location confidence.
- Classification confidence.

Create interactive analytical rankings for:

- Corners with the highest recorded incident count.
- Corners with the highest collision rate.
- Corners with the highest incident rate per 1,000 car passages.
- Highest first-lap incident exposure.
- Highest restart incident exposure.
- Highest wet-condition incident rate.
- Corners frequently associated with safety car deployment.
- Corners with unusually high collision-to-overtake ratios.

Normalise metrics by exposure.

Account for differences in:

- Number of races.
- Number of participating cars.
- Laps completed.
- Weather exposure.
- Competitive encounters.
- Circuit layout.
- Race phase.

Distinguish zero observed incidents from missing incident information.

Allow users to investigate all supporting historical records behind each ranking.

# 11. GLOBAL OVERTAKING OPPORTUNITY ATLAS

Build an interactive intelligence map of all circuits and corners.

Allow users to discover:

- Corners with the most genuine overtakes.
- Corners with zero observed overtakes over the covered period.
- Corners where overtakes are unusually rare.
- Straights with the highest passing frequency.
- Corners that generate opportunities later in the lap.
- Passing locations strongly associated with tyre advantages.
- Passing locations associated with braking advantages.
- Locations associated with overtaking assistance.
- Locations where drivers frequently lose positions.
- High-risk, low-reward passing locations.
- Locations with high successful-pass conversion rates.
- Locations associated with unsuccessful attempts where reliably detectable.

Build an interpretable Overtaking Opportunity Index.

Investigate suitable components such as:

- Historical pass rate.
- Competitive encounter frequency.
- Relative closing speed.
- Tyre performance advantage.
- Track geometry.
- Braking opportunity.
- Corner exit characteristics.
- Available overtaking assistance.
- Defensive difficulty.
- Historical incident probability.

Publish the methodology, assumptions, weights, validation results and uncertainty.

Distinguish the absence of observed overtaking from evidence that overtaking is inherently difficult.

# 12. TYRE INTELLIGENCE LAB

Build a comprehensive tyre research environment.

Analyse every available tyre stint across all five seasons.

Estimate or calculate:

- Compound-specific pace.
- Degradation per lap.
- Warm-up characteristics.
- Relative compound performance.
- Tyre performance drop-off.
- Stint length distributions.
- Pace consistency.
- Compound crossover points.
- Competitive stint duration.
- Pit stop timing.
- Tyre age advantage associated with overtaking.
- Wet-weather tyre performance.
- Intermediate tyre performance.
- Constructor-specific degradation.
- Driver-specific tyre management.

Account for confounding factors:

- Fuel load trends.
- Traffic.
- Safety cars.
- Track evolution.
- Weather.
- Driver effects.
- Constructor effects.
- Race phase.
- Pit in-laps.
- Pit out-laps.

Use appropriate statistical models rather than relying exclusively on raw lap-time differences.

Build interactive visualisations including:

- Tyre degradation curves.
- Compound crossover charts.
- Estimated remaining competitive stint life.
- Driver tyre comparisons.
- Constructor tyre comparisons.
- Circuit-specific degradation sensitivity.
- Overtaking probability versus tyre age difference.
- Strategy crossover surfaces.
- Tyre performance across regulation eras.

Do not imply access to private tyre temperature, pressure or wear sensor data unless such information is genuinely available.

Clearly label estimates and their uncertainty.

# 13. DRIVER RACECRAFT PROFILER

Create a detailed historical profile for every driver who competed during the selected period.

Analyse:

- Overtaking frequency.
- Overtakes per competitive encounter.
- Defensive position retention.
- Opening-lap performance.
- Restart performance.
- Braking behaviour.
- Tyre management.
- Wet-weather performance.
- Traffic management.
- Circuit-specific strengths.
- Corner-specific strengths.
- Teammate comparisons.
- Incident exposure.
- Performance under sustained pressure.
- Performance with tyre disadvantages.
- Performance with tyre advantages.
- Relative attacking efficiency.
- Relative defensive efficiency.

Build driver-specific historical heatmaps.

Identify the types of corners where individual drivers are particularly strong or vulnerable.

Attempt to distinguish driver performance from constructor competitiveness through suitable statistical controls and teammate comparisons.

Display sample sizes and uncertainty.

Avoid simplistic rankings that primarily reflect the competitiveness of the car.

Build an interactive comparison mode that allows users to compare drivers across seasons, constructors, circuits, corners, race phases and tyre conditions.

# 14. CONSTRUCTOR PERFORMANCE INTELLIGENCE

Create a historical intelligence profile for every constructor.

Investigate:

- Straight-line performance.
- Acceleration.
- Braking performance.
- Low-speed corner performance.
- Medium-speed corner performance.
- High-speed corner performance.
- Tyre degradation.
- Pit stop performance.
- Reliability.
- Traffic sensitivity.
- Following-car performance.
- Race pace consistency.
- Strategic performance.
- Qualifying-to-race performance differences.
- Circuit-specific strengths.
- Circuit-specific weaknesses.
- Seasonal performance evolution.

Identify observable differences in the types of corners where constructors gain or lose time.

Investigate publicly documented upgrades alongside subsequent performance changes.

Account for confounding variables.

Identify patterns in when particular constructors become vulnerable to overtaking.

Do not claim access to private aerodynamic maps, power unit settings, internal engineering decisions or proprietary technical specifications.

# 15. STRATEGY FAILURE DETECTION

Build a historical strategy audit engine.

Investigate potentially costly strategic decisions such as:

- Pitting too early.
- Pitting too late.
- Choosing an unsuitable compound.
- Failing to cover an undercut.
- Rejoining into traffic.
- Extending a deteriorating tyre stint.
- Losing opportunities under safety cars.
- Incorrectly anticipating weather changes.
- Documented pit stop mistakes.
- Unfavourable restart positioning.

For each flagged decision, provide:

- Race context.
- Information available at the time.
- Actual decision.
- Subsequent race outcome.
- Alternative plausible decisions.
- Estimated time consequences.
- Estimated position consequences.
- Assumptions.
- Confidence intervals where appropriate.
- Supporting evidence.
- Alternative explanations.

Avoid evaluating decisions exclusively through hindsight.

Build a counterfactual strategy simulation engine using appropriate estimates for:

- Tyre degradation.
- Pit loss.
- Traffic.
- Track position.
- Overtaking probability.
- Weather scenarios.
- Safety car probability.
- Relative race pace.

Allow users to explore how alternative decisions might have changed race outcomes.

Clearly distinguish simulation from observed historical results.

# 16. HISTORICAL RACE REPLAY STUDIO

Build a flagship interactive historical race reconstruction experience.

Allow users to replay available races from the selected five-year period.

Include:

- Animated circuit map.
- Moving driver markers.
- Driver identifiers.
- Team colours.
- Lap counter.
- Race position tower.
- Timing gaps.
- Tyre compound.
- Tyre age.
- Speed telemetry.
- Throttle telemetry.
- Braking telemetry.
- Gear telemetry.
- Pit stop events.
- Race control messages.
- Safety car periods.
- Virtual safety car periods.
- Red flags.
- Overtake markers.
- Incident markers.
- Interactive race timeline.
- Playback speed controls.
- Pause.
- Rewind.
- Timeline scrubbing.
- Driver selection.
- Driver comparison.

Allow users to click any driver and investigate their historical telemetry.

Automatically highlight significant racing events.

Enable event investigation mode.

When an overtake or incident is selected, synchronise:

- Race playback.
- Circuit map.
- Driver telemetry.
- Timing gaps.
- Tyre data.
- Event timeline.
- Supporting evidence.

Clearly label interpolated positions.

Do not represent reconstructed data as exact high-frequency tracking or original broadcast footage.

Optimise playback for smooth performance.

# 17. PREDICTIVE OVERTAKING ENGINE

Develop predictive models that estimate the probability of an on-track pass during an upcoming corner, segment or lap.

Potential input features include:

- Current gap.
- Closing rate.
- Recent lap-time differential.
- Tyre age difference.
- Tyre compound difference.
- Estimated degradation.
- Recent corner exit performance.
- Relative straight-line speed.
- Relative braking performance.
- Track geometry.
- Weather.
- Race phase.
- Traffic.
- Constructor characteristics.
- Driver characteristics.
- Applicable overtaking assistance.
- Historical passing rates.

Proactively investigate additional useful features.

Evaluate suitable models, potentially including:

- Logistic regression.
- Gradient boosting.
- Random forests.
- Other appropriate interpretable approaches.

Begin with a transparent baseline.

Only retain additional model complexity if it produces meaningful and validated improvement.

Prevent data leakage.

Use only information available before the predicted event.

Implement suitable chronological splits, held-out races, held-out circuits and regulation-era comparisons.

Evaluate:

- Precision.
- Recall.
- PR-AUC.
- ROC-AUC.
- Brier score.
- Probability calibration.
- Generalisation across circuits.
- Generalisation across seasons.
- Performance across regulation eras.

Explain predictions using suitable feature attribution methods.

Create a predictive risk-versus-reward dashboard that estimates:

- Probability of a successful pass.
- Probability of retaining position.
- Expected time gain.
- Estimated incident probability where adequately modelled.
- Alternative upcoming opportunities.
- Uncertainty.

Do not present unvalidated predictions as operational certainty.

# 18. VIRTUAL RACE STRATEGIST

Build an interactive scenario-analysis environment.

Allow users to configure:

- Circuit.
- Race.
- Lap.
- Attacking driver.
- Defending driver.
- Tyre compounds.
- Tyre ages.
- Gap.
- Relative pace.
- Weather.
- Traffic.
- Race phase.

The system should investigate:

- Which upcoming corner may offer the strongest passing opportunity.
- Expected probability of a successful move.
- Relevant contributing factors.
- Estimated risk.
- Whether waiting for a later opportunity could be preferable.
- Potential consequences of pitting.
- Alternative strategic options.

Allow users to modify individual variables and immediately observe how modelled outcomes change.

Create sensitivity visualisations.

Make it possible to compare alternative scenarios side by side.

This is a historical research and simulation environment, not a claim of access to an operational Formula One pit wall.

# 19. NATURAL LANGUAGE RESEARCH TERMINAL

Build an AI-assisted research interface connected to the genuine analytical database.

Example queries:

- Which corners at Monaco had the most recorded incidents from 2022 to 2026?
- Which corners had zero observed on-track passes?
- Which circuits have the greatest overtaking frequency?
- Which corners produce the greatest number of opportunities later in the lap?
- What percentage of Turn 1 overtakes at Bahrain involved a tyre age advantage?
- Which drivers are particularly effective at overtaking on older tyres?
- Which constructors appear most vulnerable after extended tyre stints?
- Which circuits exhibit the strongest relationship between degradation and overtaking?
- Which historical strategic decisions produced the greatest estimated avoidable time loss?
- Which drivers appear to defend particularly effectively under sustained pressure?
- How does restart overtaking differ from ordinary green-flag racing?
- How have overtaking patterns changed across regulation eras?

Every generated answer must be grounded in genuine database queries or validated analytical records.

Display:

- Answer.
- Supporting charts.
- Dataset.
- Filters.
- Sample size.
- Methodology.
- Source references.
- Coverage limitations.
- Uncertainty.

Do not allow the system to invent statistics.

Use safe, read-only analytical query mechanisms.

If an external LLM is unavailable, create a functional structured-query research interface instead.

# 20. ORIGINAL RESEARCH AND DISCOVERY ENGINE

Do not limit this project to displaying historical statistics.

Actively conduct original research.

Independently generate, investigate, refine and validate research hypotheses.

Potential areas of investigation include:

- Systematically underutilised overtaking opportunities.
- Corners that indirectly create passing opportunities several segments later.
- Constructors that appear unusually vulnerable under specific tyre conditions.
- Drivers exhibiting unusually strong defensive efficiency.
- Unexpected relationships between weather and overtaking.
- High-risk, low-reward passing locations.
- Circuit-specific strategic inefficiencies.
- Changes in racing behaviour across regulation eras.
- Repeatable historical strategy errors.
- Interactions between race phase, traffic and tyre degradation.
- Situations where tyre advantage does not translate into successful overtaking.
- Situations where theoretically difficult overtaking locations become viable.
- The relationship between following-car pace loss and subsequent passing opportunities.
- Differences between opportunities created and opportunities converted.

These are examples, not restrictions.

Develop your own research questions based on the data.

Account for multiple hypothesis testing, selection bias and alternative explanations.

Create a structured research findings library.

Every finding must contain:

- Research question.
- Dataset.
- Methodology.
- Sample size.
- Result.
- Statistical uncertainty.
- Alternative explanations.
- Limitations.
- Practical implications.
- Supporting charts.
- Sources.
- Validation status.

Separate preliminary hypotheses from validated findings.

Prioritise discoveries that could be useful to actual motorsport strategy or performance analysts.

# 21. MULTIPLE DEDICATED DASHBOARDS

The application must not place every analytical feature on one enormous, overwhelming dashboard.

Build a modular product with distinct analytical workspaces.

Potential workspaces include:

## Global Intelligence Command Centre

Overall research coverage, major findings, global racing trends, circuit selection and historical comparisons.

## Circuit Intelligence Atlas

Interactive circuit maps, corner-level research, historical passing rates, incident exposure and track characteristics.

## Corner Investigation Workspace

Detailed investigation of any individual corner or track segment.

## Overtake Intelligence

Searchable overtaking database, contributing factor analysis and event reconstruction.

## Incident Intelligence

Collision and incident maps, normalised risk metrics and historical event records.

## Tyre Intelligence Lab

Degradation analysis, compound comparisons, stint modelling and tyre-related passing opportunities.

## Driver Racecraft

Driver profiles, historical strengths, weaknesses and comparative analysis.

## Constructor Performance

Car performance patterns, constructor comparisons and seasonal evolution.

## Strategy Intelligence

Strategic decision audits, historical alternatives and race outcome simulations.

## Race Replay Studio

Historical telemetry-based race reconstruction.

## Predictive Analytics

Modelled passing opportunities, uncertainty and scenario exploration.

## Virtual Race Strategist

Interactive hypothetical race situations.

## Research Terminal

Natural language or structured research queries.

## Research Findings

Original discoveries and supporting evidence.

## Live Research Observatory

Actual data processing, research and development progress.

## Data Coverage and Methodology

Complete transparency regarding sources, limitations, validation and statistical methods.

These workspace names and groupings are suggestions rather than rigid requirements.

Independently determine the best information architecture.

You may combine or subdivide workspaces where that improves usability.

Each workspace must have a distinct purpose, logical visual hierarchy and appropriate analytical tools.

# 22. GLOBAL FILTERING AND CROSS-WORKSPACE NAVIGATION

Implement shared filters for relevant dimensions:

- Season.
- Race.
- Circuit.
- Circuit layout.
- Driver.
- Constructor.
- Corner.
- Track segment.
- Tyre compound.
- Tyre age.
- Weather.
- Race phase.
- Event type.
- Regulation era.
- Detection confidence.
- Data coverage.

Preserve user context when navigating between related analytical workspaces.

For example:

If I select Monaco, Turn 1 and the 2022–2026 period in Circuit Intelligence, I should be able to open the corresponding Incident Intelligence, Overtake Intelligence or Tyre Intelligence view without manually configuring those filters again.

Use URL-based filter states where appropriate.

Support shareable research investigations.

Enable exports of relevant charts, data and research findings.

All relevant charts and tables must remain synchronised.

# 23. PREMIUM UI/UX DESIGN

The website must have exceptional visual quality.

I do not want a generic AI-generated dashboard containing dozens of equally sized cards, random gradients, excessive text and a complicated sidebar.

The interface should feel like a sophisticated motorsport intelligence product.

Take conceptual inspiration from:

- Formula One pit wall interfaces.
- Professional financial intelligence terminals.
- Aerospace monitoring systems.
- Premium data visualisation platforms.
- Modern productivity applications.
- Professional engineering software.
- High-end motorsport broadcast graphics.

Create an original product identity.

Design principles:

- Strong typography.
- Precise alignment.
- Consistent spacing.
- Sophisticated colour usage.
- Excellent visual hierarchy.
- High readability.
- Carefully controlled information density.
- Clear navigation.
- Meaningful negative space.
- High-quality custom visualisations.
- Compact but readable analytical displays.
- Consistent interaction patterns.
- Monospaced numerical values where appropriate.
- Purposeful use of colour.
- Minimal visual clutter.

Consider a premium charcoal-based visual identity with controlled red, amber, teal and neutral accents.

However, independently evaluate whether a better visual direction exists.

Do not restrict yourself to a particular colour palette if another design system is stronger.

Avoid:

- Excessive gradients.
- Unnecessary glassmorphism.
- Oversized cards.
- Generic dashboard templates.
- Excessive borders.
- Overcomplicated menus.
- Random animations.
- Dense text blocks.
- Decorative charts without analytical purpose.

Build a coherent design system with reusable:

- Typography styles.
- Colour tokens.
- Spacing tokens.
- Chart styles.
- Navigation components.
- Tooltips.
- Drawers.
- Dialogs.
- Filter controls.
- Loading states.
- Empty states.
- Error states.
- Motion primitives.

The product should be visually impressive without sacrificing analytical usability.

# 24. PROGRESSIVE DISCLOSURE

The underlying system will be extremely complicated.

The user experience must not be.

Implement progressive disclosure throughout the application.

Level 1: Essential insights and important visualisations.

Level 2: Detailed charts, comparisons and historical investigations.

Level 3: Individual event records, underlying data, methodology, statistical assumptions and supporting evidence.

Avoid displaying every analytical variable by default.

Use:

- Contextual investigation panels.
- Expandable sections.
- Interactive tooltips.
- Comparison modes.
- Drill-downs.
- Side drawers.
- Full-screen investigation views.
- Advanced filter panels.
- Search.
- Command palettes where appropriate.

An unfamiliar user should understand what the product does quickly.

An experienced analyst should still have access to the full underlying complexity.

# 25. FLAGSHIP CIRCUIT INTERACTION DESIGN

The circuit map must be one of the central visual elements of the website.

Do not squeeze an important circuit into a tiny dashboard card.

Build beautiful and technically accurate interactive circuit representations.

Requirements:

- Accurate geometry.
- Clearly numbered corners.
- Smooth pan and zoom.
- Selectable segments.
- Interactive event markers.
- Historical overtaking heatmaps.
- Historical incident heatmaps.
- Relative speed overlays.
- Tyre advantage overlays.
- Animated racing trajectories.
- Corner-level performance comparisons.
- Timeline-based historical filtering.
- Full-screen investigation mode.
- Contextual analytical panels.

When I click a corner, the relevant historical information should update immediately and smoothly.

Allow users to toggle between different analytical layers.

Make comparisons across seasons and conditions intuitive.

Do not sacrifice geographic or analytical accuracy for visual styling.

# 26. ADVANCED DATA VISUALISATION

Develop appropriate interactive visualisations, potentially including:

- Circuit heatmaps.
- Animated driver trajectories.
- Synchronised telemetry charts.
- Multi-driver speed comparisons.
- Corner event density maps.
- Tyre degradation curves.
- Tyre degradation surfaces.
- Compound crossover charts.
- Race position evolution charts.
- Statistical distributions.
- Correlation matrices.
- Sankey diagrams.
- Parallel coordinates.
- Event reconstruction timelines.
- Strategy comparison timelines.
- Probability calibration plots.
- Research confidence visualisations.
- Historical regulation-era comparisons.
- Interactive scatter plots.
- Exposure-normalised risk visualisations.

Choose the correct visualisation for each analytical problem.

Do not add charts solely for decorative purposes.

Every chart must have:

- Meaningful labels.
- Appropriate units.
- Clear legends.
- Useful tooltips.
- Accurate scales.
- Data coverage information where relevant.
- Sample sizes where appropriate.
- Clearly communicated uncertainty.

Build cross-chart interaction and highlighting where useful.

# 27. ANIMATION AND INTERACTION QUALITY

I want the product to feel extremely smooth and polished.

Build a coherent motion design system.

Potential interactions include:

- Smooth workspace transitions.
- Shared-element transitions.
- Animated circuit selection.
- Fluid chart updates.
- Animated heatmap changes.
- Smooth map zooming.
- Contextual panel expansion.
- Animated driver trajectories.
- Responsive chart highlighting.
- Synchronised cross-chart hover states.
- Subtle hover feedback.
- Loading skeletons.
- Progressive data rendering.
- Elegant empty states.
- Smooth comparison transitions.
- Animated research progress indicators.
- Purposeful navigation feedback.

Evaluate suitable libraries such as Motion and appropriate rendering frameworks.

Use Canvas, WebGL or GPU-accelerated rendering when it meaningfully improves visual performance.

Animation should communicate changes in information and relationships.

Avoid animations that slow users down.

Avoid unnecessary decorative movement.

Support reduced-motion preferences.

Measure actual interaction smoothness and frame rates.

Do not assume the website is smooth simply because animation libraries are installed.

# 28. LIVE RESEARCH OBSERVATORY

This is a major requirement.

I want to be able to open the website while the project is being researched, developed and processed, and see what is happening.

Build a genuine live research monitoring workspace.

The observatory should expose actual execution state for supported processes.

Display:

- Current research objectives.
- Dynamically discovered tasks.
- Running processes.
- Completed processes.
- Failed processes.
- Queued work.
- Task dependencies.
- Historical races downloaded.
- Races processed.
- Circuits mapped.
- Corners mapped.
- Telemetry records ingested.
- Overtaking events detected.
- Incident records collected.
- Validation checks performed.
- Data quality issues.
- Model training status.
- Statistical analysis progress.
- Newly generated research hypotheses.
- Newly validated discoveries.
- Active technical blockers.
- Recent execution logs.

Where authorised interfaces expose actual agent activity, integrate that information.

If internal Codex agent visibility is unavailable, do not pretend otherwise.

Instead, instrument application-level research jobs, worker processes, test runs, build processes and project task registries.

Explicitly distinguish:

- Application execution.
- Research pipeline execution.
- Development task status.
- Agent activity, where genuinely available.
- Historical completed jobs.

Never fabricate:

- Agent names.
- Agent activity.
- Research progress.
- Completion percentages.
- Execution logs.
- Processing counts.
- Estimated time remaining.

Show indeterminate progress when total work cannot be reliably estimated.

The user should never have to guess whether the system is actively processing data or displaying previously completed results.

# 29. LIVE OBSERVATORY TECHNICAL INFRASTRUCTURE

Build actual monitoring infrastructure rather than a decorative dashboard.

Implement an appropriate combination of:

- Persistent job registry.
- Structured execution events.
- Unique job identifiers.
- Task dependency graphs.
- Start timestamps.
- Completion timestamps.
- Error states.
- Retry status.
- Heartbeats.
- Checkpointing.
- Work-unit counts.
- Data ingestion counters.
- Structured logs.
- Execution summaries.
- Research finding events.
- Data quality alerts.
- Build events.
- Test events.

Use Server-Sent Events, WebSockets or suitable polling for real-time updates.

Persist execution state so it remains recoverable after application restarts.

Where appropriate, allow authorised users to:

- Inspect jobs.
- View relevant logs.
- Pause supported jobs.
- Resume supported jobs.
- Retry failed jobs.
- Trigger specific research pipelines.

Protect credentials, secrets, private execution information and sensitive infrastructure details.

Do not expose unrestricted terminal execution through the website.

Use instrumentation that is efficient and does not substantially interfere with research workloads.

# 30. LIVE DISCOVERY FEED

Create a continuously updated research discovery feed.

As the research pipeline identifies potentially interesting patterns, generate structured research records.

Examples:

- A corner appears to have unusually high collision exposure.
- A circuit appears to exhibit strong tyre-related overtaking patterns.
- A constructor appears unusually vulnerable after extended tyre stints.
- A particular corner frequently creates opportunities later in the lap.
- A historical strategy decision appears to have produced avoidable time loss.

These examples are hypothetical research directions.

Each generated discovery must show:

- What was identified.
- Which dataset produced it.
- Relevant filters.
- Supporting evidence.
- Sample size.
- Statistical uncertainty.
- Alternative explanations.
- Validation status.
- Associated investigation links.

Distinguish:

- Preliminary hypothesis.
- Analysis in progress.
- Supported finding.
- Independently validated finding.
- Rejected hypothesis.

Allow the user to investigate discoveries immediately as they become available.

# 31. PROGRESSIVE WEBSITE AVAILABILITY

Do not require the entire five-year research programme to finish before the application becomes usable.

Build the application so completed research becomes accessible incrementally.

Once a race is ingested, its supported analytical features should become available.

Once a circuit is mapped, it should become explorable.

Once an overtaking event is validated, it should appear in the relevant databases.

Once an analytical model is evaluated, its supported predictive functionality should become available.

Incomplete areas must be clearly labelled.

Do not silently substitute synthetic data for missing research.

Prioritise a working vertical slice early:

- One genuine historical race.
- Accurate circuit geometry.
- Functional data ingestion.
- Functional event detection.
- One interactive analytical dashboard.
- Live processing observability.

Then expand systematically to the full five-year scope.

Avoid spending all available execution resources on frontend decoration before validating the underlying analytical pipeline.

# 32. ADVANCED INVESTIGATION EXPERIENCE

Build a unified investigation mode that connects analytical modules.

When investigating an overtake, users should be able to simultaneously view:

- The circuit.
- Relevant corners.
- Attacking driver.
- Defending driver.
- Relative positions.
- Telemetry traces.
- Tyre compounds.
- Tyre age.
- Closing speed.
- Race phase.
- Traffic.
- Race control information.
- Pit stop history.
- Potential contributing factors.
- Historical comparisons.
- Relevant research findings.

Synchronise all visualisations.

Allow seamless movement between:

- Historical reconstruction.
- Comparative analysis.
- Statistical investigation.
- Predictive simulation.

Minimise unnecessary navigation.

The interface should feel like an analytical workstation rather than a collection of unrelated webpages.

# 33. TECHNICAL ARCHITECTURE

Independently determine the most appropriate architecture after inspecting the environment and existing project.

Potential technologies include:

## Frontend

- Next.js.
- React.
- TypeScript.
- Tailwind CSS.
- Customised component primitives.
- Motion.
- Apache ECharts.
- Plotly.
- D3.
- Canvas.
- WebGL.

## Backend

- Python.
- FastAPI.
- Polars.
- NumPy.
- SciPy.
- Statsmodels.
- Scikit-learn.
- Appropriate machine learning frameworks.

## Data infrastructure

- PostgreSQL or equivalent relational storage.
- DuckDB.
- Parquet.
- Columnar analytical storage.
- Appropriate caching.
- Precomputed aggregation tables.
- Background workers.
- Persistent job queues.

These are suggestions, not mandatory technology choices.

Choose the architecture based on:

- Dataset size.
- Query patterns.
- Development complexity.
- Performance.
- Maintainability.
- Cost.
- Available environment.
- Deployment requirements.
- Handover requirements.

Create an explicit data model covering relevant entities such as:

- Seasons.
- Meetings.
- Sessions.
- Circuit layouts.
- Track segments.
- Drivers.
- Constructors.
- Laps.
- Telemetry.
- Weather.
- Tyre stints.
- Pit stops.
- Overtaking events.
- Incidents.
- Race control events.
- Strategy evaluations.
- Research findings.
- Model predictions.
- Source provenance.
- Data quality reports.
- Execution jobs.

Separate data acquisition, transformation, modelling, analytical services, APIs and presentation layers.

Do not tightly couple the frontend to individual raw data sources.

Build reproducible analytical pipelines.

Document important architectural decisions.

# 34. PERFORMANCE ENGINEERING

The application must remain responsive despite potentially processing millions of telemetry records.

Measure and optimise:

- Initial page load.
- Workspace navigation.
- Filter response times.
- Chart rendering.
- Race replay frame rates.
- Database query latency.
- Memory usage.
- Network payload sizes.
- Browser responsiveness.
- Mobile performance.
- Data ingestion throughput.
- Analytical processing throughput.

Use appropriate techniques including:

- Query-specific data delivery.
- Precomputed aggregations.
- Efficient indexes.
- Columnar data processing.
- Lazy loading.
- Virtualised tables.
- Caching.
- Incremental processing.
- Efficient telemetry downsampling.
- Background computation.
- Web workers where beneficial.

Do not load the complete historical telemetry dataset into the browser.

Optimise visualisations for large datasets.

Measure actual performance.

Document bottlenecks and the decisions made to address them.

# 35. RESPONSIVE DESIGN

Optimise the primary analytical experience for desktop and laptop screens.

The mobile version should still be genuinely usable.

Support:

- Desktop workstations.
- Standard laptops.
- Tablets.
- Mobile devices.

On mobile, intelligently prioritise relevant information rather than attempting to squeeze the entire desktop workspace into a narrow viewport.

Ensure:

- Readable typography.
- Accessible navigation.
- Appropriate chart scaling.
- Touch-friendly interactions.
- Functional circuit maps.
- Usable filters.
- Responsive investigation panels.
- Stable layouts.

Test actual rendered pages at multiple viewport sizes.

# 36. ACCESSIBILITY AND SECURITY

Implement appropriate accessibility standards.

Include:

- Keyboard navigation.
- Accessible labels.
- Readable contrast.
- Focus indicators.
- Reduced-motion support.
- Accessible chart descriptions where practical.
- Meaningful loading and error states.

Implement appropriate security measures:

- Credential management.
- Environment variables.
- Input validation.
- Safe database queries.
- Access controls.
- Appropriate rate limits.
- Protection against injection.
- Restricted administrative operations.
- Secure job monitoring.
- Safe handling of external data.
- Dependency auditing.

Respect source licensing and data redistribution restrictions.

Use authorised resources.

Do not bypass authentication, access controls or API restrictions.

# 37. INDEPENDENT REVIEW AND CONTINUOUS IMPROVEMENT

Do not consider the first functioning implementation the final version.

Establish multiple independent review cycles.

Dynamically determine which specialists, agents or tools are useful for reviewing the project.

Evaluate:

- Data acquisition.
- Historical coverage.
- Motorsport domain accuracy.
- Statistical methodology.
- Overtaking detection accuracy.
- Circuit mapping accuracy.
- Incident classification.
- Predictive model reliability.
- Frontend functionality.
- Visual design.
- Information architecture.
- Interaction design.
- Animation quality.
- Responsive design.
- Accessibility.
- Performance.
- Security.
- Overall product quality.

For every major workspace:

1. Implement the functionality.
2. Launch the actual application.
3. Inspect the rendered interface.
4. Capture screenshots.
5. Test important user interactions.
6. Evaluate readability and hierarchy.
7. Identify weaknesses.
8. Correct weaknesses.
9. Repeat relevant tests.
10. Conduct independent review where available.

Use browser automation extensively.

Do not rely exclusively on source code inspection to judge visual quality.

Actually interact with the product.

Create:

- Unit tests.
- Integration tests.
- End-to-end tests.
- Data validation tests.
- Statistical correctness tests.
- Model evaluation tests.
- Performance benchmarks.

Manually verify representative historical overtakes and incidents against independent evidence.

Measure event detection accuracy and corner assignment accuracy.

If the available evidence is insufficient to evaluate a feature reliably, disclose that limitation rather than inventing a validation result.

Do not award inflated quality scores to your own work.

Continue improving the project where measurable weaknesses remain.

# 38. PRODUCT ACCEPTANCE CRITERIA

Evaluate the project against objective and qualitative criteria:

- Historical data coverage.
- Data provenance.
- Analytical accuracy.
- Research originality.
- Statistical credibility.
- Event detection reliability.
- Corner mapping reliability.
- Predictive model validation.
- Interface clarity.
- Visual sophistication.
- Navigation simplicity.
- Animation quality.
- Interaction responsiveness.
- Accessibility.
- Performance.
- Security.
- Maintainability.
- Documentation.
- Handover readiness.

The target is professional research-grade quality.

Do not treat arbitrary self-assigned scores as evidence of completion.

Use measurable results wherever possible.

# 39. HANDOVER READINESS

Another development agent may take over this project after the foundational implementation.

Therefore, the codebase must be easy to understand, extend and redesign.

Maintain:

- Modular frontend components.
- Clearly separated backend services.
- Documented API contracts.
- Stable data schemas.
- Reusable visualisation components.
- Design tokens.
- Clearly defined application state.
- Reproducible research pipelines.
- Documented model artefacts.
- Tests.
- Version-controlled architectural decisions.
- Straightforward local installation.

Provide API documentation with example requests and responses.

Document how a new frontend can consume existing analytical services without modifying the underlying data infrastructure.

Avoid unnecessary dependence on your current execution environment.

Ensure the project can be transferred through an appropriate GitHub repository or equivalent source-code package.

Large datasets should be reproducible from documented pipelines or transferable through authorised storage arrangements rather than being unnecessarily committed to Git.

Provide a handover package containing:

- Repository structure.
- Setup instructions.
- Environment variable template.
- Database migration instructions.
- Data acquisition instructions.
- Model execution instructions.
- API documentation.
- Design system documentation.
- Current research coverage.
- Current implementation status.
- Known weaknesses.
- Recommended next steps.

The foundational architecture must support substantial future UI/UX improvements without requiring the research engine to be rebuilt.

# 40. USER VISIBILITY THROUGHOUT DEVELOPMENT

Keep me informed about meaningful progress.

Provide access to the actual running application as early as practical.

Where supported, maintain an accessible development or preview URL.

Provide clear information about:

- What is currently running.
- What has been completed.
- What data has been acquired.
- Which races are available.
- Which dashboards are functional.
- Which research processes are active.
- Which discoveries have been made.
- Which findings remain unverified.
- Which tests have passed.
- Which problems are blocking progress.

Maintain the live Research Observatory alongside the development process.

I want to be able to explore the application while additional research is being completed.

Do not make progress appear greater than it genuinely is.

# 41. FINAL DELIVERABLES

Deliver:

- Fully functioning web application.
- Complete source code.
- Modular technical architecture.
- Database schema.
- Data acquisition pipelines.
- Historical datasets where redistribution is permitted.
- Reproducible analytical pipelines.
- Validated statistical analyses.
- Predictive model artefacts.
- Automated tests.
- Model evaluation reports.
- Research methodology.
- Data coverage report.
- Source attribution register.
- Live execution monitoring infrastructure.
- Original research findings library.
- Deployment configuration.
- Installation instructions.
- Technical documentation.
- Design system documentation.
- Screenshots of major interfaces.
- Handover documentation.
- Portfolio-ready project description.

Produce an executive research report highlighting the strongest original findings.

For every major finding, include supporting evidence, uncertainty and practical implications.

Provide a final summary distinguishing:

- What was built.
- What is functional.
- What was independently verified.
- What historical coverage was achieved.
- What remains uncertain.
- Which functionality is incomplete.
- Which limitations are caused by unavailable public data.
- Which areas require further development.

# 42. DEFINITION OF DONE

The project should not be considered complete merely because the website exists.

Completion requires:

- Every completed Grand Prix in the selected five-year period has been registered.
- Accessible historical data has been ingested through reproducible pipelines.
- Missing datasets are explicitly documented.
- Historical circuit layouts are mapped.
- Corner-level intelligence is functional.
- Overtaking detection is implemented and evaluated.
- Incident classification is implemented.
- Tyre degradation analysis is functional.
- Driver comparisons are functional.
- Constructor comparisons are functional.
- Historical race replay works for supported sessions.
- Strategy simulations work with documented assumptions.
- Predictive models have genuine out-of-sample evaluations.
- Multiple analytical workspaces function correctly.
- Global filters function correctly.
- Charts use real data.
- Research findings are traceable to evidence.
- Live monitoring displays genuine execution state.
- The application has undergone visual review.
- Important interactions have been tested.
- Known limitations are disclosed.
- The codebase is ready for independent handover.

If some requirements cannot be satisfied because of external data availability, infrastructure limitations or unavailable execution capabilities, document precisely what is missing and why.

Do not falsely claim completion.

# 43. EXECUTION PRIORITIES

Independently determine the optimal execution order.

However, respect the following principles:

- Build and validate the underlying research engine early.
- Establish a working historical data pipeline.
- Deliver a functional vertical slice before attempting full-scale expansion.
- Build the live observatory early enough that I can monitor research progress.
- Expand historical coverage systematically.
- Maintain frontend and backend separation.
- Improve UI/UX continuously without allowing cosmetic work to delay essential research.
- Preserve a functional application throughout development.
- Validate discoveries independently.
- Maintain handover readiness.

You may reorganise priorities if your inspection identifies a better approach.

The overall objectives matter more than adherence to a rigid task sequence.

# 44. START IMMEDIATELY

Inspect the existing environment, available capabilities, existing codebase, available agents, connectors, MCP servers, skills and authorised data sources.

If an existing application is present, launch and inspect it.

Identify its current strengths and weaknesses.

Determine the optimal architecture and execution strategy.

Dynamically allocate work.

Establish persistent project tracking.

Begin implementing and validating the research infrastructure.

Make the application available progressively.

Continue researching, developing, testing, reviewing and improving the project.

Do not stop at presenting a proposal.

Do not stop at generating a visually impressive prototype.

Do not substitute fabricated data for genuine research.

Do not unnecessarily restrict yourself to the specific examples provided in this document.

Proactively identify additional research questions, analytical techniques, product features and technical improvements that could make the platform exceptional.

Use independent judgement.

Think beyond the original specification.

The final objective is to create an original Formula One racing intelligence platform with exceptional analytical depth, credible historical research, premium user experience, smooth interactive visualisations and genuine execution transparency.

Build something that could demonstrate meaningful value to a professional Formula One strategy or performance analyst.

Begin execution now.
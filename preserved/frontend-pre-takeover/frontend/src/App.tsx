import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ApexProvider } from "./state/ApexContext";
import { CircuitCornerLab } from "./workspaces/CircuitCornerLab";
import { CommandCentre } from "./workspaces/CommandCentre";
import { DriverConstructorLab } from "./workspaces/DriverConstructorLab";
import { EncountersIncidents } from "./workspaces/EncountersIncidents";
import { HistoricalAtlas } from "./workspaces/HistoricalAtlas";
import { LivePitWall } from "./workspaces/LivePitWall";
import { ObservatoryCoverage } from "./workspaces/ObservatoryCoverage";
import { OvertakeAutopsyStudio } from "./workspaces/OvertakeAutopsyStudio";
import { PredictiveBacktestLab } from "./workspaces/PredictiveBacktestLab";
import { RaceReplayStudio } from "./workspaces/RaceReplayStudio";
import { ResearchCopilotLab } from "./workspaces/ResearchCopilotLab";
import { StrategyPitWall } from "./workspaces/StrategyPitWall";
import { TelemetryCompare } from "./workspaces/TelemetryCompare";
import { TyreIntelligence } from "./workspaces/TyreIntelligence";

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <ApexProvider>
        <AppShell>
          <Routes>
            <Route path="/" element={<CommandCentre />} />
            <Route path="/atlas" element={<HistoricalAtlas />} />
            <Route path="/circuits" element={<CircuitCornerLab />} />
            <Route path="/replay" element={<RaceReplayStudio />} />
            <Route path="/telemetry" element={<TelemetryCompare />} />
            <Route path="/autopsy" element={<OvertakeAutopsyStudio />} />
            <Route path="/autopsy/:overtakeId" element={<OvertakeAutopsyStudio />} />
            <Route path="/encounters" element={<EncountersIncidents defaultTab="encounters" />} />
            <Route path="/incidents" element={<EncountersIncidents defaultTab="incidents" />} />
            <Route path="/drivers" element={<DriverConstructorLab />} />
            <Route path="/constructors" element={<DriverConstructorLab />} />
            <Route path="/tyres" element={<TyreIntelligence />} />
            <Route path="/strategy" element={<StrategyPitWall />} />
            <Route path="/predictive" element={<PredictiveBacktestLab defaultView="backtest" />} />
            <Route path="/tournament" element={<PredictiveBacktestLab defaultView="tournament" />} />
            <Route path="/research" element={<ResearchCopilotLab />} />
            <Route path="/observatory" element={<ObservatoryCoverage />} />
            <Route path="/live" element={<LivePitWall />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AppShell>
      </ApexProvider>
    </BrowserRouter>
  );
};

export default App;

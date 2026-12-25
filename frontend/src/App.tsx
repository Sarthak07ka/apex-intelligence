import React from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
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

interface ErrorBoundaryState {
  error: Error | null;
}

class WorkspaceErrorBoundary extends React.Component<{ children: React.ReactNode; resetKey: string }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidUpdate(prevProps: { resetKey: string }) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  render() {
    if (this.state.error) {
      return (
        <div className="apex-panel p-6 border-[#EF4444]/40 space-y-2 text-xs">
          <div className="font-mono-num text-[#F87171] font-semibold uppercase tracking-wider">Workspace Render Error</div>
          <div className="text-[#CBD5E1]">{this.state.error.message || "An unexpected rendering error occurred."}</div>
          <button
            onClick={() => this.setState({ error: null })}
            className="px-3 py-1 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[#EDF2F7]"
          >
            Retry Workspace
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

const WorkspaceRoutes: React.FC = () => {
  const { pathname } = useLocation();
  return (
    <WorkspaceErrorBoundary resetKey={pathname}>
      <div key={pathname} className="apex-route-enter">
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
          <Route path="/drivers" element={<DriverConstructorLab initialTab="drivers" />} />
          <Route path="/constructors" element={<DriverConstructorLab initialTab="constructors" />} />
          <Route path="/tyres" element={<TyreIntelligence />} />
          <Route path="/strategy" element={<StrategyPitWall />} />
          <Route path="/predictive" element={<PredictiveBacktestLab defaultView="backtest" />} />
          <Route path="/tournament" element={<PredictiveBacktestLab defaultView="tournament" />} />
          <Route path="/research" element={<ResearchCopilotLab />} />
          <Route path="/observatory" element={<ObservatoryCoverage />} />
          <Route path="/live" element={<LivePitWall />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>
    </WorkspaceErrorBoundary>
  );
};

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <ApexProvider>
        <AppShell>
          <WorkspaceRoutes />
        </AppShell>
      </ApexProvider>
    </BrowserRouter>
  );
};

export default App;

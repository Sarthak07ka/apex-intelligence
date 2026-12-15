from apex.models.backtester import HistoricalBacktester

class Forbidden:
    def __getattr__(self, name):
        raise AssertionError('Data or artifact accessed: ' + name)

def test_backtest_blocks_unapproved_models_before_read():
    engine = HistoricalBacktester(Forbidden(), Forbidden())
    assert engine.run_lap_backtest(2024, 1, 15)['reason'] == 'NO_INDEPENDENTLY_APPROVED_MODELS'

def test_backtest_blocks_quarantined_race_before_read():
    engine = HistoricalBacktester(Forbidden(), Forbidden())
    assert engine.run_lap_backtest(2026, 1, 15)['reason'] == 'QUARANTINED_RACE'

from safetwin.config import Settings
from safetwin.domain import Prediction, now
from safetwin.runtime import Runtime


def prediction(status="WARNING", rules=None):
    return Prediction(anomaly_score=1.5, threshold=1, status=status, top_features=["temperature"],
                      rule_triggered=rules or [], data_quality="GOOD", model_version="test", timestamp=now())


def test_proactive_alert_only_dedup_clear_and_no_queue():
    runtime = Runtime(Settings(_env_file=None, database_url=None))
    runtime.handle_prediction("MOTOR_001", prediction())
    runtime.handle_prediction("MOTOR_001", prediction("ANOMALY"))
    alerts = runtime.proactive.snapshot()
    assert len(alerts) == 1 and alerts[0]["priority"] == "P1"
    assert alerts[0]["creates_tasks"] is False
    assert not runtime.incidents and not runtime.tasks
    assert runtime.queues["RESPONSE"].empty()
    runtime.handle_prediction("MOTOR_001", prediction("NORMAL"))
    assert runtime.proactive.snapshot()[0]["status"] == "CLEARED"


def test_safety_rules_enter_unified_response_not_proactive_plan():
    runtime = Runtime(Settings(_env_file=None, database_url=None))
    runtime.handle_prediction("MOTOR_001", prediction("ANOMALY", ["TEMP_DANGER"]))
    assert not runtime.proactive.snapshot()
    assert len(runtime.incidents) == 1
    assert runtime.queues["RESPONSE"].qsize() == 1
    assert next(iter(runtime.incidents.values()))["priority"] == "P0"


def test_legacy_predictive_work_migrates_without_losing_history():
    import asyncio
    async def run():
        settings = Settings(_env_file=None, database_url=None)
        runtime = Runtime(settings)
        await runtime.start()
        item = runtime.incident("MOTOR_001", now(), "INCIDENT", "P1", "legacy work", "legacy")
        await runtime.queues["RESPONSE"].join()
        assert runtime.tasks
        item["kind"] = "PREDICTION"  # Represent the previous persisted architecture.
        await runtime.close()
        migrated = Runtime(settings)
        await migrated.start()
        try:
            assert migrated.incidents[item["id"]]["status"] == "ARCHIVED_PROACTIVE"
            assert all(task["status"] == "SUPERSEDED" for task in migrated.tasks.values())
            assert migrated.snapshot()["detections"] == []
            assert migrated.snapshot()["proactive_alerts"][0]["creates_tasks"] is False
            assert set(migrated.queues) == {"RESPONSE"}
        finally: await migrated.close()
    asyncio.run(run())

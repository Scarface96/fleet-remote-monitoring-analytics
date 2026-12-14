import pandas as pd

from fleet_monitoring import generate_data


def test_generation_is_reproducible():
    a = generate_data.generate(seed=7)
    b = generate_data.generate(seed=7)
    for x, y in zip(a, b):
        pd.testing.assert_frame_equal(x, y)


def test_shapes_and_keys():
    machines, tele, fails = generate_data.generate(seed=1)
    assert len(machines) == 40
    assert machines["machine_id"].is_unique
    assert len(tele) == 40 * generate_data.DAYS * 24
    assert set(fails["machine_id"]) <= set(machines["machine_id"])
    assert (fails["restored_at"] > fails["failed_at"]).all()


def test_no_readings_while_down():
    _, tele, _ = generate_data.generate(seed=1)
    down = tele[tele["state"] == "down"]
    # Sensor faults can write garbage into any row, but genuine readings never appear
    plausible = down["engine_temp_c"].between(20, 120)
    assert not plausible.any()

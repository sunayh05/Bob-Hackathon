import numpy as np

from eyecontrol.gaze.calibration import GazeCalibration, nine_point_targets


def test_polynomial_mapper_recovers_known_linear_mapping() -> None:
    features = np.asarray(
        [[x, y, x * 0.25] for x, y in ((0, 0), (1, 0), (0, 1), (1, 1), (0.4, 0.7), (0.8, 0.2))]
    )
    targets = np.column_stack(
        (100 + 600 * features[:, 0] - 30 * features[:, 1], 50 + 400 * features[:, 1])
    )
    mapper = GazeCalibration(800, 600)
    mapper.fit(features, targets)
    prediction = mapper.predict((0.3, 0.6, 0.075))
    assert np.allclose(prediction, (262.0, 290.0), atol=1e-7)


def test_prediction_clamps_to_screen_bounds() -> None:
    mapper = GazeCalibration(100, 80)
    mapper.fit([(0, 0), (1, 0), (0, 1), (1, 1)], [(-100, -50), (200, -50), (-100, 200), (200, 200)])
    assert mapper.predict((0, 0)) == (0.0, 0.0)


def test_calibration_json_round_trip(tmp_path) -> None:
    mapper = GazeCalibration(800, 600)
    mapper.fit([(0, 0), (1, 0), (0, 1), (1, 1)], [(10, 20), (700, 30), (20, 500), (710, 520)])
    path = tmp_path / "calibration.json"
    mapper.save(path)
    loaded = GazeCalibration.load(path)
    assert loaded.screen_width == 800
    assert loaded.screen_height == 600
    assert np.allclose(loaded.predict((0.25, 0.75)), mapper.predict((0.25, 0.75)))


def test_nine_point_grid_is_row_major() -> None:
    targets = nine_point_targets(1000, 800)
    assert len(targets) == 9
    assert targets[0][0] < targets[1][0] < targets[2][0]
    assert targets[0][1] == targets[2][1] < targets[3][1]

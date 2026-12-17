from pipeline.progress import Reporter


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def reporter(lines, clock=None):
    return Reporter(lines.append, clock=clock or Clock(), interval=10)


def test_known_total_reports_every_five_percent():
    lines = []
    stage = reporter(lines).stage("Step", total=40, unit="batches")

    for _ in range(4):
        stage.advance(detail="near 35.6, -79.1")

    assert lines == [
        "Step: 2/40 batches (5%), near 35.6, -79.1",
        "Step: 4/40 batches (10%), near 35.6, -79.1",
    ]


def test_unknown_total_reports_every_n():
    lines = []
    stage = reporter(lines).stage("Step", unit="rows read", every=1000)

    for _ in range(5):
        stage.advance(500)

    assert lines == ["Step: 1,000 rows read", "Step: 2,000 rows read"]


def test_reports_after_interval_without_a_new_step():
    lines = []
    clock = Clock()
    stage = reporter(lines, clock).stage("Step", total=1000)

    stage.advance()
    clock.now = 11
    stage.advance()
    stage.advance()

    assert lines == ["Step: 2/1,000 (0%)"]


def test_quiet_without_a_writer():
    Reporter().stage("Step", total=1).advance()

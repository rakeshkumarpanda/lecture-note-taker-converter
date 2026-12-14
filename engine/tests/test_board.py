"""Board mode: a board that fills slowly is saved once, at its fullest, without the trainer."""
import cv2
import numpy as np

from lecturenotes.slides import extract_slides


def _board_video(path, fps=2):
    w, h = 960, 540
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (w, h))
    lines = ["def fit(X, y):", "  w = solve(X, y)", "  return w", "loss = (y - Xw)^2", "grad = -2X(y - Xw)",
             "w = w - lr * grad"]
    frames = 0
    for board in range(2):
        for sec in range(36):                       # writing for 36 seconds, a little each second
            img = np.full((h, w, 3), 245, np.uint8)
            text = lines if board == 0 else [l.upper() for l in reversed(lines)]
            chars = sec * 3
            y = 70
            for line in text:
                part = line[:max(0, chars)]
                chars -= len(line)
                cv2.putText(img, part, (40, y), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (30, 30, 30), 2)
                y += 70
            # the trainer walks across in front of the board
            x = 100 + (sec * 37) % 700
            cv2.rectangle(img, (x, 150), (x + 140, h), (60, 90, 160), -1)
            for _ in range(fps):
                vw.write(img)
                frames += 1
        for _ in range(4 * fps):                    # wiped board
            vw.write(np.full((h, w, 3), 245, np.uint8))
    vw.release()
    return path


def test_board_is_saved_full_and_without_trainer(tmp_path):
    video = _board_video(tmp_path / "board.avi")
    found = extract_slides(video, tmp_path / "assets", sample_seconds=1.0)
    boards = [s for s in found if "board_" in s.image]
    assert len(boards) == 2, [s.image for s in found]
    img = cv2.imread(str(tmp_path / boards[0].image))
    # the trainer (a brown block, BGR 60, 90, 160) is mostly gone from the saved board
    trainer = np.count_nonzero((img[:, :, 2] > 140) & (img[:, :, 0] < 100))
    assert trainer < 0.03 * img.shape[0] * img.shape[1], trainer / (img.shape[0] * img.shape[1])
    # the last line written is on the saved board
    assert boards[0].time > 25


def test_board_off_for_plain_slides(tmp_path):
    from conftest import write_video
    video = write_video(tmp_path / "s.avi", [("One", 20), ("Two", 20)])
    found = extract_slides(video, tmp_path / "assets", sample_seconds=1.0)
    assert [s.image.split("/")[-1].split("_")[0] for s in found] == ["slide", "slide"]

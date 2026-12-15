from shocksim.core.lsl_status import OFF, READY, WAITING, LslStatus


def test_levels() -> None:
    assert LslStatus().level() == OFF
    assert LslStatus(streams_live=True, error="x").level() == OFF
    assert LslStatus(streams_live=True).level() == WAITING
    assert LslStatus(streams_live=True, eeg_found=True).level() == WAITING
    assert LslStatus(streams_live=True, recorder_connected=True).level() == WAITING
    both = LslStatus(streams_live=True, eeg_found=True, recorder_connected=True)
    assert both.level() == READY


def test_text_names_what_is_missing() -> None:
    assert "EEG stream and recorder" in LslStatus(streams_live=True).text()
    assert LslStatus(streams_live=True, eeg_found=True).text().endswith("recorder")
    assert "FakeEEG" in LslStatus(True, True, True, "FakeEEG").text()
    assert "NOT sent" in LslStatus(error="boom").text()

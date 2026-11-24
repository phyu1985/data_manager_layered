""" 編集セッションのGUIを開く。従来の実行例の入口。
"""
from UseCase.sample_analysis_session import AnalysisSession, CalculateAnalysis, DemoContext, SaveReview, prepare
from View.analysis_session import AnalysisPage, AnalysisWindow, ReviewPage, main, run

__all__ = [
    "AnalysisPage",
    "AnalysisSession",
    "AnalysisWindow",
    "CalculateAnalysis",
    "DemoContext",
    "ReviewPage",
    "SaveReview",
    "main",
    "prepare",
    "run",
]


if __name__ == "__main__":
    main()

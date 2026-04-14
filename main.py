import sys

from tkinter import Tk

from gui import TradingBotGUI

if __name__ == "__main__":
    test_mode = "--test" in sys.argv
    root = Tk()
    app = TradingBotGUI(root, test_mode=test_mode)
    root.geometry("860x620")
    root.mainloop()

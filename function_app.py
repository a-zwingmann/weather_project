import logging

import azure.functions as func

from weather_pipeline import main

app = func.FunctionApp()


@app.timer_trigger(schedule="0 0 6 * * *", arg_name="timer", run_on_startup=False)
def weather_pipeline_timer(timer: func.TimerRequest) -> None:
    if timer.past_due:
        logging.warning("Timer is past due, running now.")
    main()

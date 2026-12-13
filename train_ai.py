
import numpy as np
import pandas as pd
import joblib
from pathlib import Path
from lightgbm import LGBMRegressor

VERSION = "GT aisistem V4.5"

folder = Path(
    "/content/drive/MyDrive/GT aisistem V2/Binance-data"
)

symbols = [
    "BTCUSDT",
    "ETHUSDT",
    "SOLUSDT",
    "XRPUSDT"
]

datasets = []
cost = 0.0014

for symbol in symbols:
    d = pd.read_parquet(
        folder / f"{symbol}-V43.parquet"
    ).sort_index()

    x = pd.DataFrame(index=d.index)

    for period in [1, 3, 6, 12, 48, 288]:
        x[f"return_{period}"] = (
            d.close.pct_change(period)
        )

    x["trend"] = d.trend
    x["atr"] = d.atr / d.close
    x["volume"] = d.volume_ratio
    x["spring"] = d.spring.astype(int)
    x["upthrust"] = d.upthrust.astype(int)

    for period in [20, 50, 200]:
        ema = d.close.ewm(
            span=period,
            adjust=False
        ).mean()

        x[f"ema_{period}"] = d.close / ema - 1

    for other in symbols:
        if other != symbol:
            x[f"asset_{other}"] = 0

    for asset in symbols:
        x[f"asset_{asset}"] = int(asset == symbol)

    entry = d.open.shift(-1)
    exit_price = d.close.shift(-6)

    future = exit_price / entry - 1

    x["target_long"] = future - cost
    x["target_short"] = -future - cost

    x["future_time"] = (
        d.index.to_series().shift(-6)
    )

    x = x.replace(
        [np.inf, -np.inf], np.nan
    ).dropna()

    datasets.append(x)

    print(symbol, "AI DATA OK", flush=True)

data = pd.concat(datasets).sort_index()

validation = pd.Timestamp(
    "2025-06-13", tz="UTC"
)

end = pd.Timestamp(
    "2025-12-13", tz="UTC"
)

train = data[
    (data.index < validation) &
    (data.future_time < validation)
]

valid = data[
    (data.index >= validation) &
    (data.future_time < end)
]

columns = [
    c for c in data.columns
    if c not in [
        "target_long",
        "target_short",
        "future_time"
    ]
]

models = {}

for direction in ["long", "short"]:

    print(
        "AI SE UCI:", direction,
        flush=True
    )

    model = LGBMRegressor(
        n_estimators=300,
        learning_rate=0.03,
        num_leaves=31,
        max_depth=8,
        min_child_samples=200,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        random_state=42,
        n_jobs=2,
        verbosity=-1
    )

    target = f"target_{direction}"

    model.fit(
        train[columns],
        train[target]
    )

    prediction = model.predict(
        valid[columns]
    )

    models[direction] = model

    print("SMER:", direction)

    for threshold in [0.001, 0.002, 0.003]:

        selected = prediction > threshold

        if selected.sum() > 0:

            actual = valid.loc[selected, target]

            print(
                "Hranice:", threshold,
                "Signaly:", selected.sum(),
                "Uspesnost:", round(
                    (actual > 0).mean() * 100, 2
                ),
                "Prumerny vynos %:", round(
                    actual.mean() * 100, 4
                )
            )

joblib.dump(
    {
        "version": VERSION,
        "models": models,
        "columns": columns
    },
    folder / "GT-V4.5-AI.joblib"
)

print("AI MODEL ULOZEN")
print("GT V4.5 TRENINK HOTOV")

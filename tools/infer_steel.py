"""Execute trusted saved artifacts on a real held-out UCI observation; never train."""
import json
import sys
import joblib
from train_models import build_features, load_dataset
from backend.config import MODEL_DIR, STEEL_DATASET_PATH

def run(index):
    frame,features=build_features(load_dataset(STEEL_DATASET_PATH))
    start=int(len(frame)*.85)
    if not 0<=index<len(frame)-start: raise ValueError('Held-out observation index outside test set.')
    row=frame.iloc[start+index]
    forecast=joblib.load(MODEL_DIR/'energy_forecast.joblib')
    anomaly=joblib.load(MODEL_DIR/'anomaly_detector.joblib')
    x=row[forecast['feature_names']].to_numpy(dtype=float).reshape(1,-1)
    prediction=float(forecast['model'].predict(x)[0])
    ax=anomaly['scaler'].transform(row[anomaly['feature_names']].to_numpy(dtype=float).reshape(1,-1))
    score=float(anomaly['model'].score_samples(ax)[0])
    band='high_statistical_deviation' if score<=-0.62 else ('elevated_statistical_deviation' if score<=-0.55 else 'flagged_statistical_deviation')
    return {'domain':'steel','horizon_minutes':15,'held_out_index':index,'held_out_records':len(frame)-start,
      'timestamp':row['date'].isoformat(),'previous_actual_kwh':float(row['lag_1']),
      'actual_kwh':float(row['Usage_kWh']),'predicted_kwh':prediction,
      'predicted_change_kwh':prediction-float(row['lag_1']),
      'anomaly_score':score,'flagged':bool(anomaly['model'].predict(ax)[0]==-1),
      'anomaly_severity_band':band if anomaly['model'].predict(ax)[0]==-1 else 'not_flagged',
      'score_interpretation':'IsolationForest negative decision value; lower = more unusual. Not a probability and not a fault diagnosis.',
      'conditions':{'previous_load_type':str(row['load_type']),'hour':int(row['hour']),'previous_reactive_kvarh':float(row['reactive_lag_1'])},
      'method':'Saved HistGradientBoosting and IsolationForest actual inference; no retraining.',
      'anomaly_interpretation':'Unusual feature combination requiring investigation, not verified waste or equipment failure.',
      'aggregate_rate_basis':'Existing 38.47% rate covers all 34,944 usable observations, including training, validation and test. IsolationForest auto threshold (-0.5 score_samples) is not a calibrated fault rate; operating regimes can influence flags.'}

if __name__=='__main__': print(json.dumps(run(int(sys.argv[1]))))

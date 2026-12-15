"""Small, reproducible Stage 6 tuning experiment. Validation selects configs; test is evaluated once per finalist."""
import json
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import joblib
from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score, balanced_accuracy_score, accuracy_score, confusion_matrix, classification_report
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier
from app.ml.dataset_loader import prepare_train_val_split
from app.ml.preprocessor import build_preprocessor


def metrics(y, pred):
    cm = confusion_matrix(y, pred, labels=[1,2,3,4,5])
    hi_total = cm[:2,:].sum()
    hi_recall = cm[:2,:2].sum()/hi_total if hi_total else 0.0
    under = cm[:2,2:].sum()/hi_total if hi_total else 0.0
    return {"macro_f1":float(f1_score(y,pred,average="macro")),"balanced_accuracy":float(balanced_accuracy_score(y,pred)),"accuracy":float(accuracy_score(y,pred)),"acuity1_recall":float(cm[0,0]/cm[0].sum()) if cm[0].sum() else 0., "acuity2_recall":float(cm[1,1]/cm[1].sum()) if cm[1].sum() else 0., "high_urgency_recall_1_2":float(hi_recall),"undertriage_rate_1_2_to_3_5":float(under),"confusion_matrix":cm.tolist()}


def main(max_rows=20000):
    splits=prepare_train_val_split(max_rows=max_rows,val_size=.15,test_size=.15,random_state=42)
    ytr,yv,yt=splits['y_train'],splits['y_val'],splits['y_test']
    candidates=[]
    grids={
      "xgb":[{"n_estimators":160,"max_depth":3,"learning_rate":.05,"subsample":.8,"colsample_bytree":.8,"min_child_weight":2},
              {"n_estimators":220,"max_depth":4,"learning_rate":.04,"subsample":.85,"colsample_bytree":.8,"min_child_weight":2},
              {"n_estimators":180,"max_depth":5,"learning_rate":.04,"subsample":.8,"colsample_bytree":.75,"min_child_weight":3}],
      "rf":[{"n_estimators":90,"max_depth":12,"min_samples_split":8,"min_samples_leaf":2,"max_features":"sqrt"},
             {"n_estimators":100,"max_depth":16,"min_samples_split":6,"min_samples_leaf":2,"max_features":"sqrt"},
             {"n_estimators":90,"max_depth":None,"min_samples_split":10,"min_samples_leaf":3,"max_features":.7}]
    }
    for fs in ['a','b']:
      Xtr,Xv,Xt=(splits[f'X_train_{fs}'],splits[f'X_val_{fs}'],splits[f'X_test_{fs}'])
      pre=build_preprocessor(splits[f'features_{fs}'])
      for family,params_list in grids.items():
        for i,params in enumerate(params_list,1):
          if family=='xgb':
            clf=XGBClassifier(**params,n_jobs=-1,objective='multi:softprob',num_class=5,eval_metric='mlogloss',random_state=42)
            y_fit=ytr-1
          else:
            clf=RandomForestClassifier(**params,class_weight='balanced',random_state=42,n_jobs=-1)
            y_fit=ytr
          pipe=Pipeline([('prep',clone(pre)),('clf',clf)])
          pipe.fit(Xtr,y_fit)
          pred=pipe.predict(Xv); pred=pred+1 if family=='xgb' else pred
          m=metrics(yv,pred)
          # Explicitly report the chosen composite as a research selection heuristic, not a clinical utility score.
          m['selection_score']=.5*m['macro_f1']+.5*m['high_urgency_recall_1_2']
          candidates.append({'feature_set':fs.upper(),'family':family,'config':i,'params':params,'validation':m,'pipeline':pipe})
          print(f"{fs.upper()} {family} config{i}: F1={m['macro_f1']:.4f} highrec={m['high_urgency_recall_1_2']:.4f} under={m['undertriage_rate_1_2_to_3_5']:.4f}",flush=True)
    # Choose best validation candidate per feature set, per family.
    finalists=[]
    for fs in ['A','B']:
      for family in ['xgb','rf']:
        pool=[c for c in candidates if c['feature_set']==fs and c['family']==family]
        finalists.append(max(pool,key=lambda c:(c['validation']['selection_score'],c['validation']['macro_f1'])))
    outdir=Path(__file__).resolve().parent.parent.parent/'reports'; modelsdir=Path(__file__).resolve().parent.parent.parent/'models'; outdir.mkdir(exist_ok=True); modelsdir.mkdir(exist_ok=True)
    final_report=[]
    for c in finalists:
      fs=c['feature_set'].lower(); Xtr,Xv,Xt=(splits[f'X_train_{fs}'],splits[f'X_val_{fs}'],splits[f'X_test_{fs}'])
      pipe=c['pipeline']; isx=c['family']=='xgb'
      # Test evaluation performed only after validation selection, on this finalist.
      ptest=pipe.predict(Xt); ptest=ptest+1 if isx else ptest
      testm=metrics(yt,ptest)
      artifact=f"stage6_{fs}_{c['family']}_tuned.joblib"; joblib.dump(pipe,modelsdir/artifact)
      final_report.append({"feature_set":c['feature_set'],"family":c['family'],"config":c['config'],"params":c['params'],"validation":c['validation'],"test_finalist":testm,"artifact":artifact})
    report={'title':'Stage 6 targeted tuning report','generated_at':datetime.now(timezone.utc).isoformat(),'selection_note':'Small fixed candidate grid; validation selection score is equally weighted Macro F1 and combined high-urgency recall. Holdout test is evaluated only for validation-selected finalists, not used for selection. Not clinical validation.','candidate_validation_results':[{'feature_set':c['feature_set'],'family':c['family'],'config':c['config'],'params':c['params'],'validation':c['validation']} for c in candidates],'finalists':final_report}
    with open(outdir/'stage6_tuning_report.json','w') as f: json.dump(report,f,indent=2)
    print(json.dumps(final_report,indent=2))

if __name__=='__main__': main()

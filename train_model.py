# train_model.py

import pandas as pd
from sklearn.tree import DecisionTreeRegressor

# Load the traffic data CSV
data = pd.read_csv('traffic_data.csv')

# Split data into features (X) and target (y)
X = data[['vehicle_count', 'avg_speed', 'time_of_day']]  # Features
y = data['green_duration']  # Target variable (green light duration)

# Initialize and train the DecisionTreeRegressor model
model = DecisionTreeRegressor()
model.fit(X, y)

# Save the trained model using joblib (for later use)
import joblib
joblib.dump(model, 'traffic_light_model.pkl')

print("Model trained and saved successfully.")

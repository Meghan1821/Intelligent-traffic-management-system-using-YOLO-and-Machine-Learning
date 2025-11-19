import pandas as pd

# Simulate traffic data
data = {
    'vehicle_count': [2, 5, 10, 15, 25, 30, 3, 7, 8, 12],
    'avg_speed': [40, 45, 30, 20, 15, 10, 40, 35, 38, 28],
    'time_of_day': [8, 8, 12, 14, 17, 18, 9, 15, 16, 20],
    'green_duration': [20, 25, 30, 45, 60, 75, 15, 25, 30, 35]  # Label: Green light duration in seconds
}

# Create a pandas DataFrame
df = pd.DataFrame(data)

# Save the DataFrame to a CSV file
df.to_csv('traffic_data.csv', index=False)

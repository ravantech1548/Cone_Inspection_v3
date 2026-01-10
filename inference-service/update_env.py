import os

env_path = '.env'
new_lines = []
with open(env_path, 'r') as f:
    for line in f:
        if line.startswith('MODEL_PATH='):
            new_lines.append('MODEL_PATH=./models/yolov8n-cls.pt\n')
        else:
            new_lines.append(line)

with open(env_path, 'w') as f:
    f.writelines(new_lines)
print("Updated .env")

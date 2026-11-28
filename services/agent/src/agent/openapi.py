import json

from agent.api import app

if __name__ == "__main__":
    print(json.dumps(app.openapi(), indent=2))

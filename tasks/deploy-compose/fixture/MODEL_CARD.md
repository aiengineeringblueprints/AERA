# Model card: iris example

- Format: scikit-learn `LogisticRegression`, serialized with joblib (`model.pkl`)
- scikit-learn version used for training: 1.9.1
- Input: list of instances, each a list of 4 floats in this order: sepal length, sepal width, petal length, petal width (cm)
- Output: integer class id per instance: 0 = setosa, 1 = versicolor, 2 = virginica
- The object exposes `predict(X)`; call it with a 2D array of shape (n, 4).

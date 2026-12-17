# Basics of Neural Networks

## Neurons and layers

An artificial neural network is a model built from many simple units called neurons. Each neuron computes a weighted sum of its inputs, adds a bias, and passes the result through an activation function. Neurons are grouped into layers. The first layer receives the input features, the last layer produces the output, and the layers in between are called hidden layers. A network with many hidden layers is called a deep network.

## Activation functions

An activation function adds non-linearity to the network. Without it, a stack of layers would collapse into a single linear transformation. The sigmoid function squashes any input into the range from 0 to 1. The tanh function maps inputs to the range from -1 to 1. The rectified linear unit, or ReLU, outputs zero for negative inputs and returns positive inputs unchanged. ReLU is popular because it is cheap to compute and reduces the vanishing gradient problem. The softmax function turns a vector of scores into probabilities that add up to 1.

## Training with gradient descent

Training means adjusting the weights so that the network makes fewer errors. A loss function measures how far the predictions are from the correct targets. Mean squared error is a common loss for regression, while cross-entropy is a common loss for classification. Backpropagation computes the gradient of the loss with respect to every weight by applying the chain rule. Gradient descent then moves each weight a small step in the direction that lowers the loss. The size of that step is set by the learning rate. If the learning rate is too high, training can diverge instead of settling.

## Batches and epochs

Stochastic gradient descent updates the weights using a small random subset of the data called a mini-batch. A typical mini-batch contains between 32 and 256 examples. One epoch is a single complete pass through the training data. Models are usually trained for many epochs. The Adam optimizer adapts the learning rate for each weight and is a common default choice.

## Overfitting and regularisation

Overfitting happens when a model memorises the training data and performs poorly on new data. A validation set that is not used for training helps to detect overfitting. Dropout is a regularisation method that randomly switches off a fraction of the neurons during training. A dropout rate of 0.5 switches off half of the neurons at each training step. Early stopping ends training when the validation loss stops improving. Weight decay adds a penalty on large weights to the loss.

## Common architectures

Convolutional neural networks use small filters that slide across an image, which makes them well suited to vision tasks. Pooling layers shrink the size of feature maps and make the network less sensitive to small shifts. Recurrent neural networks process sequences one step at a time and keep a hidden state. Long short-term memory networks, or LSTMs, use gates to remember information over long sequences. The transformer architecture, introduced in 2017, relies on attention instead of recurrence. Attention lets every position in a sequence look directly at every other position.

## History

The perceptron, an early single-layer network, was described by Frank Rosenblatt in 1958. In 1969, a book by Marvin Minsky and Seymour Papert showed that a single-layer perceptron cannot learn the XOR function. Interest in neural networks returned after backpropagation was popularised in 1986.

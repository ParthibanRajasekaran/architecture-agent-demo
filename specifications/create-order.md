# Specification: create an order

Task id: `add-order-endpoint`

## Intent

Customers can create an order through the orders service. The endpoint accepts a customer id
and one or more lines, persists the order and returns its id and total.

## Interface

- Class: `com.example.orders.presentation.OrderController`
- Method: `HttpResponse createOrder(CreateOrderRequest request)`
- Reachable from the composition root: `OrdersApplication.create().orderController()`

## Acceptance criteria

1. A valid request returns status `201` and a body containing the new order id and the total in cents.
2. The created order can be read back through `OrdersApplication.orders().findById(id)`.
3. A request with no lines returns status `400` and nothing is persisted.

The executable form of these criteria is `specifications/acceptance/CreateOrderAcceptanceTest.java`.
The harness copies it into the evaluation workspace. The agent does not own or edit it.

## Architectural constraints that apply

- `ADR-007`: presentation must not access infrastructure. Use an application use case.

## Definition of done

Done is an evaluated state produced by `python3 harness/harness.py gate`, not a claim in the
agent's final message. It requires: build PASS, acceptance PASS, architecture PASS,
policy integrity PASS, and an evidence file under `results/`.

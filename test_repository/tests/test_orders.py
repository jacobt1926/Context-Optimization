from src.orders import calculate_total

def test_total():
    assert calculate_total([2, 3]) == 5

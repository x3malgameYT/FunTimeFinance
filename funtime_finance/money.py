from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

ZERO = Decimal(0)
PRECISION = Decimal('0.0001')

def decimal(value):
    if isinstance(value, Decimal):
        result = value
    else:
        text = str(value).strip().lower().replace('\u00a0', '').replace('\u202f', '').replace(' ', '').replace('_', '')
        factor = Decimal(1)
        for suffix, multiple in [('млн', 1000000), ('kk', 1000000), ('кк', 1000000), ('тыс', 1000), ('k', 1000), ('к', 1000)]:
            if text.endswith(suffix):
                text, factor = text[:-len(suffix)], Decimal(multiple)
                break
        # A single comma is a decimal separator; repeated groups or mixed
        # separators are treated as conventional thousands / decimal notation.
        if ',' in text and '.' in text:
            if text.rfind(',') > text.rfind('.'):
                text = text.replace('.', '').replace(',', '.')
            else:
                text = text.replace(',', '')
        elif text.count(',') > 1 or text.count('.') > 1:
            separator = ',' if ',' in text else '.'
            groups = text.split(separator)
            if not all(len(g) == 3 for g in groups[1:]):
                raise ValueError('Неоднозначный формат числа')
            text = ''.join(groups)
        else:
            text = text.replace(',', '.')
        try:
            result = Decimal(text) * factor
        except InvalidOperation as exc:
            raise ValueError('Некорректное число') from exc
    if not result.is_finite() or abs(result) > Decimal('1e18'):
        raise ValueError('Число вне допустимого диапазона')
    return result

def money(value):
    return decimal(value).quantize(PRECISION, rounding=ROUND_HALF_UP)

def fmt(value, mode='full'):
    if value is None:
        return '—'
    number = decimal(value)
    if mode != 'full' and abs(number) >= 1000000:
        suffix = ' млн' if mode == 'short' else 'kk'
        return f'{number / 1000000:.2f}'.replace('.', ',') + suffix
    return f'{number:,.2f}'.replace(',', ' ').replace('.', ',').removesuffix(',00')

def positive_int(value):
    n = decimal(value)
    if n != int(n) or not 0 < n <= 1000000000:
        raise ValueError('Количество должно быть целым числом от 1 до 1 000 000 000')
    return int(n)

def purchase_calculator(sale_price, quantity, other_cost=0, margin=0, desired_profit=0):
    price, cost, target, profit = map(decimal, (sale_price, other_cost, margin, desired_profit))
    count = positive_int(quantity)
    if price < 0 or cost < 0 or profit < 0 or not 0 <= target < 100:
        raise ValueError('Цена и расходы ≥ 0; маржа от 0 до 100% (не включая 100)')
    revenue = price * count
    allowed = min(revenue * (1 - target / 100), revenue - profit) - cost
    return {'revenue': revenue, 'max_purchase': money(allowed),
            'max_unit': money(allowed / count), 'break_even': money(cost / count),
            'target_profit': max(profit, revenue * target / 100)}

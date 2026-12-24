"""Encode SPI frames. The application writer enforces sector and page bounds."""
from programmer import SPI, CS, FIFO, wr

SECTOR=4096

def transfer(data):
    return wr(FIFO,128)+wr(CS,0)+wr(SPI,*data)+wr(CS,1)+wr(FIFO,0)

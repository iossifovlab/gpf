import { Component, Input, ChangeDetectionStrategy } from '@angular/core';
import { PhenoToolResultsPerEffect } from '../pheno-tool/pheno-tool-results';
import * as d3 from 'd3';

@Component({
  // An attribute selector: the host is an SVG or a table element.
  // eslint-disable-next-line @angular-eslint/component-selector
  selector: '[gpf-pheno-tool-results-chart-per-effect]',
  templateUrl: './pheno-tool-results-chart-per-effect.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class PhenoToolResultsChartPerEffectComponent {
  @Input() public effectResults: PhenoToolResultsPerEffect;
  @Input() public yScale: d3.ScaleLinear<number, number>;

  public get maleEndY(): number {
    const endNegative = this.effectResults.maleResult.negative.rangeStart;
    const endPositive = this.effectResults.maleResult.positive.rangeStart;
    return this.yScale(Math.min(endNegative, endPositive)) + 20;
  }

  public get femaleEndY(): number {
    const endNegative = this.effectResults.femaleResult.negative.rangeStart;
    const endPositive = this.effectResults.femaleResult.positive.rangeStart;
    return this.yScale(Math.min(endNegative, endPositive)) + 20;
  }
}
